"""Read-only local sampler QA on Chromium. Tour runs accelerated for the test only."""

import argparse
import json
import os
from pathlib import Path

from playwright.sync_api import sync_playwright


def wait_started(page):
    page.evaluate("""async() => {
      if(sound.paused) throw Error('Playback not requested');
      if(sound.currentTime>0)return;
      await new Promise((ok,no)=>{
        const timer=setTimeout(()=>no(Error('Playback timeout')),5000);
        const progress=()=>{
          if(sound.currentTime>0){
            clearTimeout(timer);
            sound.removeEventListener('timeupdate',progress);
            ok();
          }
        };
        sound.addEventListener('timeupdate',progress);
      });
    }""")


def verify(file, screenshot):
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=os.getenv("CHROMIUM_PATH"))
        try:
            ctx = browser.new_context(offline=True)
            page = ctx.new_page()
            errors, requests = [], []
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.on(
                "request",
                lambda r: (
                    requests.append(r.url)
                    if r.url.startswith(("http:", "https:"))
                    else None
                ),
            )
            page.goto(file.resolve().as_uri())
            page.set_default_timeout(6000)
            assert page.locator(".profile").count() == 182, errors
            assert page.locator("#lang option").count() == 33
            for width in (320, 375, 720, 1280):
                page.set_viewport_size({"width": width, "height": 920})
                assert page.evaluate(
                    "document.documentElement.scrollWidth <= innerWidth"
                ), width
                if screenshot and width in (320, 1280):
                    page.screenshot(path=str(screenshot) + str(width) + ".png")

            page.click("#seve")
            wait_started(page)
            assert page.evaluate("current.name==='Sève' && !sound.paused")
            page.click("#save")
            page.click("#silex")
            wait_started(page)
            assert page.evaluate("current.name==='Silex' && !sound.paused")
            page.click("#play")
            assert page.evaluate("sound.paused")
            page.click("#save")
            page.click("#favorites")
            assert page.locator(".profile").count() == 2
            with page.expect_download() as save:
                page.click("#export")
            favorites = json.loads(save.value.path().read_bytes())["favorites"]
            assert [v["id"] for v in favorites] == ["ff_seve", "fm_silex"]
            assert all("src" not in v and "license" in v for v in favorites)
            page.click("#reset")
            page.select_option("#engine", "supertonic")
            assert page.locator(".profile").count() == 31
            page.select_option("#lang", "ar")
            assert page.locator(".profile").count() == 1
            page.click(".profile")
            assert page.evaluate("current.lang==='ar' && $('sentence').dir==='auto'")
            page.click("#reset")
            page.fill("#search", "seve")
            assert page.locator(".profile").count() == 1
            page.click("#reset")
            played = page.evaluate("""async ()=>{
              for(const c of clips){
                await new Promise((ok,no)=>{
                  const timer=setTimeout(()=>no(Error(c.id+' timeout')),5000);
                  const onError=()=>no(Error(c.id+' invalid audio'));
                  sound.addEventListener('playing',()=>{
                    sound.removeEventListener('error',onError);
                    clearTimeout(timer);
                    ok();
                  },{once:true});
                  sound.addEventListener('error',onError,{once:true});
                  $('clip-'+c.id).querySelector('button').click();
                });
                if(current!==c||sound.src!==c.src||sound.paused||!Number.isFinite(sound.duration)||
                  Math.abs(sound.duration-c.duration)>.15)throw Error(c.id+' duration');
                sound.pause();
              }
              return clips.length;
            }""")
            page.set_viewport_size({"width": 375, "height": 740})
            page.evaluate("""() => {
              window.order=[];
              sound.defaultPlaybackRate=5;
              // 'playing' may repeat after buffering. Capture completion before
              // the page switches to the following source.
              sound.addEventListener("ended",()=>window.order.push(current.lang),true);
            }""")
            page.click("#tour")
            page.evaluate("""async()=> {
                if(sound.ended&&position===-1)return;
                await new Promise((ok,no)=>{
                  const timer=setTimeout(()=>no(Error('Tour timeout')),48000);
                  sound.addEventListener("ended",()=>{
                    if(sound.ended&&position===-1){clearTimeout(timer);ok()}
                  });
                })
            }""")
            assert page.evaluate("order.join(',')===langs.join(',')"), page.evaluate(
                "order"
            )
            assert not page.locator("#notice").inner_text()
            assert not errors and not requests, (errors, requests)
            print(
                json.dumps(
                    {
                        "chromium": browser.version,
                        "hardware": False,
                        "started": played,
                        "tourLanguages": page.evaluate("order.length"),
                        "testPlaybackRate": 5,
                        "exported": len(favorites),
                        "externalRequests": len(requests),
                        "minWidth": 320,
                    }
                )
            )
        finally:
            browser.close()


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("file", type=Path)
    cli.add_argument("--screenshot", type=Path)
    args = cli.parse_args()
    verify(args.file, args.screenshot)
