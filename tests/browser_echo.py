"""Loopback-only Chromium test of the actual worklet, with no microphone or speaker."""
import base64
import functools
import json
import os
import subprocess
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from playwright.sync_api import sync_playwright

from engine.audio import Endpoint


class Files(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path == "/":
            data, mime = b"<title>Echo test</title>", "text/html"
        elif self.path == "/sdk/audio-worklet.mjs":
            data = (Path(__file__).resolve().parents[1] / "sdk/audio-worklet.mjs").read_bytes()
            mime = "text/javascript"
        else:
            self.send_error(404)
            return
        self.send_response(200)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Permissions-Policy", "microphone=(), camera=()")
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *args):
        pass


def flite(voice, text):
    pcm = subprocess.check_output([
        "ffmpeg", "-hide_banner", "-v", "error", "-f", "lavfi", "-i",
        f"flite=text={text}:voice={voice}", "-ar", "48000", "-ac", "1",
        "-f", "f32le", "pipe:1",
    ])
    return base64.b64encode(pcm).decode("ascii")


def run():
    samples = {
        "far": flite("slt", "I will be here to talk about the newest project and answer your question."),
        "near": flite("rms", "Please stop talking now."),
    }
    with ThreadingHTTPServer(("127.0.0.1", 0), Files) as server, sync_playwright() as pw:
        thread = threading.Thread(target=functools.partial(server.serve_forever, .05), daemon=True)
        thread.start()
        try:
            browser = pw.chromium.launch(executable_path=os.getenv("CHROMIUM_PATH"))
            page = browser.new_page()
            page.goto(f"http://127.0.0.1:{server.server_port}/")
            result = page.evaluate("""
            async ({far,near}) => {
              const decode=s=>new Float32Array(Uint8Array.from(atob(s),x=>x.charCodeAt(0)).buffer);
              const speaker=decode(far), caller=decode(near);
              async function simulate(echoGuard, duplex, feedback, localBargeIn=true) {
                const rate=48000;
                const ctx=new OfflineAudioContext(1,rate*6,rate);
                await ctx.audioWorklet.addModule('/sdk/audio-worklet.mjs');
                const node=new AudioWorkletNode(ctx,'ollobu-duplex',{
                  channelCount:1,channelCountMode:'explicit',outputChannelCount:[1]
                });
                const delay=ctx.createDelay(1);
                delay.delayTime.value=.08;
                const gain=ctx.createGain();
                gain.gain.value=feedback ? .56 : 0;
                node.connect(delay).connect(gain).connect(node);
                node.connect(ctx.destination);
                const source=ctx.createBufferSource();
                const clip=ctx.createBuffer(1,caller.length,rate);
                if (duplex) clip.copyToChannel(caller,0);
                source.buffer=clip;
                source.connect(node);
                source.start(.9);
                const pcm=[], pauses=[];
                let reduced=0;
                node.port.onmessage=({data})=>{
                  if (data.type==='hold') pauses.push({
                    paused:data.paused, timeMs:Math.round(data.contextTime*1000),
                    positionMs:Math.round(data.positionMs)
                  });
                  if(data.type!=='pcm') return;
                  pcm.push(String.fromCharCode(...new Uint8Array(data.pcm)));
                  if (data.echoDelayMs!==null) ++reduced;
                };
                node.port.postMessage({op:'record',capture:1,echoGuard,localBargeIn});
                node.port.postMessage({op:'queue',id:1,playback:0,samples:speaker});
                const output=(await ctx.startRendering()).getChannelData(0);
                for(let retry=0;retry<30 && pcm.length<300;retry++)
                   await new Promise(resolve=>setTimeout(resolve,10));
                node.port.close();
                return {reduced,pcm:btoa(pcm.join('')),pauses,output};
              }
              // Identical graph and waveforms, without server confirmations.
              // Measure the rendered bus itself, not just worklet messages.
              const runs={
                baseline:await simulate(false,false,true,false),
                guarded:await simulate(true,false,true),
                caller:await simulate(false,true,false),
                v3:await simulate(true,true,true,false),
                overlap:await simulate(true,true,true)
              };
              const i=runs.overlap.pauses[0].timeMs;
              for (const run of Object.values(runs)) {
                const window=run.output.subarray((i+1)*48,(i+251)*48);
                run.postPausePeak=Math.max(...window.map(Math.abs));
                delete run.output;
              }
              return runs;
            }""", samples)
            version = browser.version
            browser.close()
        finally:
            server.shutdown()
            thread.join()
    for item in result.values():
        endpoint = Endpoint()
        pcm = base64.b64decode(item.pop("pcm"))
        item["frames"] = len(pcm) // 640
        item["startMs"] = [endpoint.count * 20 for key, _ in endpoint.feed(pcm) if key == "start"]
    overlap = result["overlap"]
    # Reconstruct the start of the four hot frames using the independent caller
    # track. This is a signal-level reference, not the first semantic phoneme.
    hot = result["caller"]["startMs"][0] - 80
    pause, resume = overlap["pauses"]
    delay = pause["timeMs"] - hot
    print(json.dumps({"chromium": version, "rate": 48000, "runs": result,
                      "firstHotFrameMs": hot, "localPauseAfterHotMs": delay}))
    assert pause["paused"] and not resume["paused"]
    assert pause["positionMs"] == resume["positionMs"]
    assert not result["guarded"]["pauses"]
    assert not result["v3"]["pauses"]
    assert overlap["postPausePeak"] == 0 < result["v3"]["postPausePeak"]
    assert 0 < delay < 150
    assert all(item["frames"] == 300 for item in result.values())
    assert result["baseline"]["startMs"] and not result["guarded"]["startMs"]
    assert result["overlap"]["startMs"][0] >= 900
    assert abs(result["overlap"]["startMs"][0] - result["caller"]["startMs"][0]) <= 40


if __name__ == "__main__":
    run()
