#!/usr/bin/env python3
"""Opens a built page in a real browser and tries it as a reader would. Run: look.py PAGE.html [photo.jpg]
Prints one line for each fault. Uses Chromium, so it says nothing about Safari."""
import io, pathlib, sys
from playwright.sync_api import sync_playwright
SIZES = dict(phone=(390, 664), small=(360, 560), laptop=(1280, 800), sideways=(740, 360))
def run(url, photo=None):
    bad, shots = [], []
    with sync_playwright() as p:
        b = p.chromium.launch()
        for name, (w, h) in SIZES.items():
            g = b.new_context(viewport=dict(width=w, height=h), reduced_motion='reduce', has_touch=w < 1000).new_page(); say = lambda m: bad.append(f'{name}: {m}')
            g.on('pageerror', lambda e: say(f'error: {e}')); g.goto(url); g.wait_for_timeout(300)
            for v in g.evaluate("[...document.querySelectorAll('.deck')].map(d=>d.id)"):
                n = g.evaluate(f"document.querySelectorAll('#{v} .card').length")
                for k in range(n):
                    i = g.evaluate(f"(()=>{{jump({{v:'{v}',c:{k}}});return card('{v}',{k}).id}})()"); g.wait_for_timeout(60)
                    for turn in range(2):
                        r = g.evaluate("""([v,k])=>{const c=card(v,k), im=c.querySelector('.scene img'), out=[], W=innerWidth, hit=[...c.querySelectorAll('button,a,.words,h2')].filter(e=>e.getClientRects().length);
                          if(document.documentElement.scrollWidth>W)out.push('the page is wider than the screen');
                          for(const e of hit){const r=e.getBoundingClientRect(); if(r.left<-1||r.right>W+1)out.push('off the side: '+(e.textContent||e.className).slice(0,30)); if(e.tagName==='BUTTON'&&r.height<43)out.push('small to tap: '+(e.textContent||e.className).slice(0,30))}
                          const boxes=hit.filter(e=>e.tagName!=='A').map(e=>[e,e.getBoundingClientRect()]); boxes.forEach(([a,r],i)=>boxes.slice(i+1).forEach(([b,q])=>{if(!a.contains(b)&&!b.contains(a)&&Math.min(r.bottom,q.bottom)-Math.max(r.top,q.top)>2&&Math.min(r.right,q.right)-Math.max(r.left,q.left)>2)out.push('overlap: '+a.textContent.slice(0,20)+' / '+b.textContent.slice(0,20))}));
                          out.tall=0; return [out, c.getBoundingClientRect().height, im.complete&&im.naturalWidth>0]}""", [v, k])
                        for x in r[0]: say(f'{i}: {x}')
                        if name == 'phone' and r[1] > h - 40: say(f'{i}: the card is {round(r[1] - (h - 60))} px taller than a phone screen')
                        if not r[2]: g.wait_for_timeout(500); g.evaluate("([v,k])=>card(v,k).querySelector('.scene img').naturalWidth>0", [v, k]) or say(f'{i}: the picture did not load')
                        if photo and name == 'phone': shots.append(g.screenshot())
                        if turn or not g.locator(f'[id="{i}"] .slip:visible').count(): break
                        g.locator(f'[id="{i}"] .slip:visible').first.click(); g.wait_for_timeout(60)
                        if not g.locator(f'[id="{i}"] .after .words').text_content().strip(): say(f'{i}: the answer is empty')
            for v in g.evaluate("VIEWS.map(e=>e.id)"):
                g.evaluate(f"jump({{v:'{v}',c:0}})"); g.wait_for_timeout(120)
                if g.evaluate("document.documentElement.scrollWidth>innerWidth"): say(f'{v}: wider than the screen')
                g.wait_for_timeout(150)
                g.evaluate(f"[...document.querySelectorAll('[id=\"{v}\"] img')].filter(i=>i.src.startsWith('data:image/svg')||i.complete&&!i.naturalWidth).length") and say(f'{v}: a picture is missing')
                if photo and name == 'phone': shots.append(g.screenshot())
            # the ways a reader moves: forward to the end, the map, a card from the map, and Back
            try:
                g.evaluate("sessionStorage.clear()"); g.goto('about:blank'); g.goto(url); g.wait_for_timeout(200); n = g.evaluate("DECKS.quick.cards.length")
                for k in range(1, n): g.locator(f'#quick .card:nth-child({k}) .next:visible, #quick .card:nth-child({k}) .slip:visible').first.click(); g.wait_for_timeout(450); g.evaluate("now.c") == k or (g.locator(f'#quick .card:nth-child({k}) .next:visible').first.click(), g.wait_for_timeout(450)); g.evaluate("now.c") == k or say(f'the arrow did not reach quick card {k + 1}')
                g.locator('#zoom').click(); g.wait_for_timeout(450); g.evaluate("now.v") == 'all' or say('All cards did not open'); g.locator('#all .mini').first.click(); g.wait_for_timeout(450); g.evaluate("now.v+now.c") == 'quick0' or say('a card on the map did not open'); g.go_back(); g.wait_for_timeout(300); g.evaluate("now.v") == 'all' or say('Back did not return to the map')
                g.go_back(); g.wait_for_timeout(300); g.evaluate("now.v+now.c") == f'quick{n - 1}' or say('Back did not return to the card')
            except Exception as e: say(f'moving about failed: {str(e).splitlines()[0]}')
            g.context.close()
        b.close()
    if photo:
        from PIL import Image
        I = [Image.open(io.BytesIO(s)) for s in shots]; c = 7; W, H = I[0].size; S = Image.new('RGB', (c * (W + 8), -(-len(I) // c) * (H + 8)))
        for k, i in enumerate(I): S.paste(i, (k % c * (W + 8), k // c * (H + 8)))
        S.thumbnail((2200, 6000)); S.save(photo, quality=85)
    return sorted(set(bad))
if __name__ == '__main__':
    u = sys.argv[1]; bad = run(u if '://' in u else pathlib.Path(u).resolve().as_uri(), sys.argv[2] if len(sys.argv) > 2 else None); print(*bad or ['All good'], sep='\n'); sys.exit(bool(bad))
