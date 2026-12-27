#if UNITY_EDITOR
using System;
using System.IO;
using UnityEditor;
using UnityEngine;

namespace Ollobu.Voice.Editor
{
    // Runs from Unity's menu without requiring NUnit, a network or a microphone.
    public static class PreviewChecks
    {
        private static byte[] Wav(int rate, params short[] samples)
        {
            using (var stream = new MemoryStream())
            using (var w = new BinaryWriter(stream))
            {
                w.Write(0x46464952); w.Write(36+samples.Length*2); w.Write(0x45564157);
                w.Write(0x20746D66); w.Write(16); w.Write((short)1); w.Write((short)1);
                w.Write(rate); w.Write(rate*2); w.Write((short)2); w.Write((short)16);
                w.Write(0x61746164); w.Write(samples.Length*2);
                foreach (short sample in samples) w.Write(sample);
                return stream.ToArray();
            }
        }

        private static void Check(bool ok)
        {
            if (!ok) throw new InvalidOperationException("Échec du contrôle de préécoute.");
        }

        private static void Reject(Action operation)
        {
            try { operation(); }
            catch (InvalidDataException) { return; }
            throw new InvalidOperationException("Le lecteur a accepté une entrée invalide.");
        }

        private static void Credit(PreviewAudio audio, int expected, bool finished)
        {
            Check(audio.TryCredit(out int id, out bool done) && id==expected && done==finished);
        }

        [MenuItem("Ollobu/Vérifier le lecteur de préécoute")]
        public static void Run()
        {
            var audio = new PreviewAudio(48000);
            audio.Enqueue(1,Wav(24000,-32768,0,16384));
            audio.Enqueue(2,Wav(48000,8192));
            Check(!audio.TryCredit(out _,out _) && !audio.Drained);
            var pair = new float[4];
            audio.Render(pair,2);
            Check(pair[0]==-1f && pair[1]==-1f && pair[2]==-.5f && pair[3]==-.5f);
            Credit(audio,1,false);
            Check(!audio.TryCredit(out _,out _));
            var rest = new float[12];
            audio.Render(rest,2);
            Check(rest[2]==.25f && rest[4]==.5f && rest[8]==.25f && rest[10]==0f);
            Credit(audio,1,true);
            Credit(audio,2,false);
            Credit(audio,2,true);
            Check(audio.Drained && !audio.TryCredit(out _,out _));
            Reject(()=>audio.Enqueue(2,Wav(16000,1)));
            Reject(()=>audio.Enqueue(3,Wav(0,1)));
            Reject(()=>audio.Enqueue(3,new byte[45]));
            var stereo = Wav(24000,1);
            stereo[22] = 2;
            Reject(()=>audio.Enqueue(3,stereo));

            var queued = new PreviewAudio(44100);
            for (int i=1;i<=8;i++) queued.Enqueue(i,Wav(16000,1,1,1));
            Reject(()=>queued.Enqueue(9,Wav(16000,1)));
            queued.Render(pair,2);
            queued.Stop();
            queued.Enqueue(9,Wav(16000,1));
            queued.Render(pair,2);
            Check(Array.TrueForAll(pair,x=>x==0) && !queued.TryCredit(out _,out _) && !queued.Drained);
            Debug.Log("Contrôles PCM, rééchantillonnage, crédits, interruption et formats invalides réussis.");
        }
    }
}
#endif
