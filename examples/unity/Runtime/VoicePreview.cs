#if !UNITY_WEBGL || UNITY_EDITOR
using System;
using System.IO;
using System.Net.WebSockets;
using System.Text;
using System.Text.RegularExpressions;
using System.Threading;
using System.Threading.Tasks;
using UnityEngine;

namespace Ollobu.Voice
{
    [Serializable]
    public sealed class TicketRequest
    {
        public string botId, text;
        public bool consent;
        public string mode = "preview";
    }

    public enum PreviewResult
    {
        RenderConfirmed, InterruptedConfirmed, StoppedLocally, AccessDenied,
        LimitReached, VoiceUnavailable, TimedOut, InvalidStream, ConnectionFailed
    }

    [DisallowMultipleComponent, RequireComponent(typeof(AudioSource))]
    public sealed class VoicePreview : MonoBehaviour
    {
        // Set this in the trusted application build, not from end-user input.
        [SerializeField] private string origin = "ws://127.0.0.1:8765";
        private Session active;
        private PreviewAudio output;
        private AudioSource speaker;
        private AudioClip carrier;
        public bool IsBusy => active != null;

        private void OnEnable() => AudioSettings.OnAudioConfigurationChanged += OnAudioChange;
        private void OnDisable()
        {
            AudioSettings.OnAudioConfigurationChanged -= OnAudioChange;
            Halt(false);
        }
        private void OnAudioChange(bool changed) => Halt(false);
        private void OnApplicationPause(bool paused) { if (paused) Halt(false); }
        public void Interrupt() => Halt(true);

        private void Halt(bool notify)
        {
            if (active == null) return;
            active.Stop(notify);
            Silence();
        }

        private void Silence()
        {
            Interlocked.Exchange(ref output,null)?.Stop();
            if (carrier == null) return;
            if (speaker != null && speaker.clip == carrier)
            {
                speaker.Stop();
                speaker.clip = null;
            }
            Destroy(carrier);
            carrier = null;
        }

        private void OnAudioFilterRead(float[] data, int channels)
        {
            PreviewAudio player = Volatile.Read(ref output);
            if (player == null) Array.Clear(data,0,data.Length);
            else player.Render(data,channels);
        }

        // Call on Unity's main thread. The host authenticates the user and
        // exchanges the exact request for a fresh single-use ticket.
        public async Task<PreviewResult> PlayAsync(string botId, string text, string lang, string voice,
            bool consent, Func<TicketRequest,CancellationToken,Task<string>> issueTicket)
        {
            if (!consent) return PreviewResult.AccessDenied;
            if (!isActiveAndEnabled || IsBusy) throw new InvalidOperationException("Lecteur indisponible.");
            if (issueTicket == null || !ValidId(botId) || !ValidId(voice) ||
                (lang != "fr" && lang != "en" && lang != "zh") ||
                string.IsNullOrWhiteSpace(text) || text.Length > 360 || text != text.Trim())
                throw new ArgumentException("Préécoute invalide.");
            if (!Uri.TryCreate(origin, UriKind.Absolute, out Uri host) ||
                !(host.Scheme == "wss" || (host.Scheme == "ws" && host.Host == "127.0.0.1")) ||
                host.AbsolutePath != "/" || host.UserInfo != "" || host.Query != "" || host.Fragment != "")
                throw new ArgumentException("Origine WSS ou boucle locale requise.");

            speaker = GetComponent<AudioSource>();
            if (!speaker.enabled || speaker.clip != null || speaker.isPlaying || speaker.mute ||
                speaker.volume <= 0 || speaker.pitch != 1 || speaker.bypassEffects)
                throw new InvalidOperationException("Utiliser une source dédiée, active, sans clip ni effet désactivé.");

            int rate = AudioSettings.outputSampleRate;
            var run = new Session(rate);
            active = run;
            try
            {
                var request = new TicketRequest { botId=botId, text=text, consent=true };
                var token = run.Lifetime.Token;
                Task<string> requestTask = issueTicket(request, token);
                if (await Task.WhenAny(requestTask,Task.Delay(10000,token)) != requestTask)
                    return run.Stopped ? PreviewResult.StoppedLocally : PreviewResult.TimedOut;
                string ticket = await requestTask;
                token.ThrowIfCancellationRequested();
                if (ticket == null || !Regex.IsMatch(ticket, @"\A[A-Za-z0-9_-]{43}\z"))
                    return PreviewResult.AccessDenied;

                // A silent looping carrier keeps this dedicated DSP path active.
                carrier = AudioClip.Create("Ollobu Preview",rate/4,1,rate,false);
                speaker.clip = carrier;
                speaker.loop = true;
                speaker.spatialBlend = 0;
                Volatile.Write(ref output,run.Audio);
                speaker.Play();
                return await run.Exchange(new Uri(host,"/v1/voice/"+botId),ticket,text,lang,voice);
            }
            catch (OperationCanceledException)
            {
                return run.Stopped ? PreviewResult.StoppedLocally : PreviewResult.TimedOut;
            }
            catch (InvalidDataException) { return PreviewResult.InvalidStream; }
            catch (Exception) { return run.Stopped ? PreviewResult.StoppedLocally : PreviewResult.ConnectionFailed; }
            finally
            {
                Silence();
                run.Lifetime.Cancel();
                run.Lifetime.Dispose();
                active = null;
            }
        }

        private static bool ValidId(string value) =>
            value != null && Regex.IsMatch(value, @"\A[A-Za-z0-9_-]{1,80}\z");

        [Serializable] private sealed class Hello
        {
            public string type="hello", mode="preview", ticket, lang, voice, style="neutral";
            public int sampleRate=16000;
            public float speed=1f;
        }
        [Serializable] private sealed class Sentence { public string type="preview", text; }
        [Serializable] private sealed class Credit { public string type; public int id; }
        [Serializable] private sealed class Reply
        {
            public string type, mode, mime, voice, key;
            public int id, turn, ack;
            public bool manualAck, renderConfirmed;
        }

        private sealed class Session
        {
            public readonly CancellationTokenSource Lifetime = new CancellationTokenSource();
            public readonly PreviewAudio Audio;
            public bool Stopped { get; private set; }
            private bool ready;
            private readonly byte[] incoming = new byte[PreviewAudio.MaxBytes];
            private readonly UTF8Encoding utf8 = new UTF8Encoding(false,true);
            private ClientWebSocket socket;

            public Session(int rate) { Audio = new PreviewAudio(rate); }

            public void Stop(bool notify)
            {
                Audio.Stop();
                Stopped = true;
                if (!notify || !ready) Lifetime.Cancel();
                else Lifetime.CancelAfter(3000);
            }

            private Task Send(string json)
            {
                var bytes = utf8.GetBytes(json);
                return socket.SendAsync(new ArraySegment<byte>(bytes), WebSocketMessageType.Text,
                                        true, Lifetime.Token);
            }

            // At most one outstanding receive. Fragmented WebSocket messages
            // are assembled before interpreting a header or decoding its WAV.
            private async Task<(WebSocketMessageType type, int count)> Receive()
            {
                int offset = 0;
                WebSocketMessageType? type = null;
                while (true)
                {
                    if (offset >= incoming.Length) throw new InvalidDataException();
                    var result = await socket.ReceiveAsync(
                        new ArraySegment<byte>(incoming,offset,incoming.Length-offset),Lifetime.Token)
                        .ConfigureAwait(false);
                    if (result.MessageType == WebSocketMessageType.Close)
                        return (WebSocketMessageType.Close,0);
                    if (type.HasValue && type != result.MessageType) throw new InvalidDataException();
                    type = result.MessageType;
                    offset += result.Count;
                    if (result.EndOfMessage) return (type.Value,offset);
                }
            }

            public async Task<PreviewResult> Exchange(Uri uri,string ticket,string text,string lang,string voice)
            {
                using (socket = new ClientWebSocket())
                {
                    Lifetime.CancelAfter(10000);
                    await socket.ConnectAsync(uri,Lifetime.Token);
                    await Send(JsonUtility.ToJson(new Hello {ticket=ticket,lang=lang,voice=voice}));
                    int header = 0, turn = 0;
                    bool sentInterrupt = false;
                    Task<(WebSocketMessageType type, int count)> receive = null;
                    while (true)
                    {
                        Lifetime.Token.ThrowIfCancellationRequested();
                        if (Stopped && !sentInterrupt)
                        {
                            await Send("{\"type\":\"interrupt\",\"ack\":1}");
                            sentInterrupt = true;
                        }
                        while (!Stopped && Audio.TryCredit(out int id,out bool done))
                        {
                            await Send(JsonUtility.ToJson(new Credit {type=done?"played":"rendered",id=id}));
                        }
                        if (receive == null) receive = Receive();
                        if (!receive.IsCompleted) { await Task.Yield(); continue; }
                        var message = await receive;
                        receive = null;
                        if (message.type == WebSocketMessageType.Close)
                        {
                            if (Stopped) return PreviewResult.StoppedLocally;
                            int code = (int)(socket.CloseStatus ?? WebSocketCloseStatus.Empty);
                            if (code == 4401 || code == 4403) return PreviewResult.AccessDenied;
                            return code == 4429 ? PreviewResult.LimitReached : PreviewResult.ConnectionFailed;
                        }
                        if (message.type == WebSocketMessageType.Binary)
                        {
                            if (Stopped) continue;
                            if (!ready || header == 0) throw new InvalidDataException();
                            var wav = new byte[message.count];
                            Buffer.BlockCopy(incoming,0,wav,0,message.count);
                            Audio.Enqueue(header,wav);
                            header = 0;
                            continue;
                        }
                        var msg = JsonUtility.FromJson<Reply>(utf8.GetString(incoming,0,message.count));
                        if (msg == null || string.IsNullOrEmpty(msg.type)) throw new InvalidDataException();
                        if (Stopped)
                        {
                            if (sentInterrupt && msg.type=="barge_in" && msg.ack==1)
                                return await Finish(PreviewResult.InterruptedConfirmed);
                            continue;
                        }
                        if (header != 0) throw new InvalidDataException();
                        if (!ready)
                        {
                            if (msg.type!="ready" || msg.mode!="preview" || msg.voice!=voice || !msg.manualAck)
                                throw new InvalidDataException();
                            ready = true;
                            Lifetime.CancelAfter(95000);
                            await Send(JsonUtility.ToJson(new Sentence {text=text}));
                            continue;
                        }
                        if (msg.type=="notice")
                            return msg.key=="call.rateLimited" ? PreviewResult.LimitReached : PreviewResult.VoiceUnavailable;
                        if (msg.type=="barge_in") return PreviewResult.StoppedLocally;
                        if (msg.type=="metrics") continue;
                        if (msg.type=="audio" && msg.id>0 && msg.mime=="audio/wav" && msg.voice==voice &&
                            msg.turn>0 && (turn==0 || msg.turn==turn))
                        {
                            turn=msg.turn;
                            header=msg.id;
                            continue;
                        }
                        if (msg.type=="drained" && msg.turn==turn && msg.renderConfirmed && Audio.Drained)
                            return await Finish(PreviewResult.RenderConfirmed);
                        throw new InvalidDataException();
                    }
                }
            }

            private async Task<PreviewResult> Finish(PreviewResult result)
            {
                ready = false;
                Lifetime.CancelAfter(1500);
                await Send("{\"type\":\"bye\"}");
                return result;
            }
        }
    }
}
#endif
