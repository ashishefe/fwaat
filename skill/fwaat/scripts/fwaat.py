#!/usr/bin/env python3
"""fwaat: fifty words at a time. Turns a words file into picture cards, and joins cards across papers.

  fwaat.py new SLUG              start a folder with empty files to fill in
  fwaat.py words SLUG            check the words: lengths, answers, sources, pictures, ideas
  fwaat.py draw SLUG [NAME ...]  draw the missing pictures (or redraw the named ones) with Codex
  fwaat.py build SLUG [--draft]  write SLUG/SLUG.html, one file that opens on this computer
  fwaat.py rename SLUG "OLD" "NEW"  rename a card everywhere at once
  fwaat.py ideas [--not SLUG]    print every idea in the library, for finding links
  fwaat.py links                 check links.json and list it
  fwaat.py web OUT               write the light web version of everything: approved links only, plus the shelf
                                 (--all: drafts and proposed links too, marked; to look at here, never to publish)
The library is $FWAAT_LIBRARY, or the path written in ~/.config/fwaat-library, or ~/fwaat."""
import base64, hashlib, html, io, json, os, pathlib, re, shutil, subprocess, sys, tempfile, unicodedata
from concurrent.futures import ThreadPoolExecutor
SKILL = pathlib.Path(__file__).resolve().parent.parent
SAVED = pathlib.Path.home() / '.config/fwaat-library'
LIB = pathlib.Path(os.environ.get('FWAAT_LIBRARY') or (SAVED.read_text().strip() if SAVED.exists() else pathlib.Path.home() / 'fwaat')).expanduser()
MAX = 50
E = html.escape
slug = lambda t: re.sub(r'[^a-z0-9]+', '-', unicodedata.normalize('NFKD', t).encode('ascii', 'ignore').decode().lower().replace("'", '')).strip('-')
TAKEN = re.compile(r'^(|place|zoom|where|all|about|quick|s\d+|meets-.*|h-.*)$') # names the page uses itself
def die(*m): sys.exit('\n'.join(map(str, m)))
def credit():
    if about(): return '<p class="meta"><a style="color:inherit;display:inline-block;padding:12px 0" href="../about/">What is this?</a></p>'
    u = config().get('skill'); return f'<p class="meta"><a style="color:inherit;display:inline-block;padding:12px 0" href="{E(u)}">Make your own cards</a></p>' if u else ''
def config(): f = LIB / 'library.json'; return json.loads(f.read_text()) if f.exists() else {}

# ---- Reading
FIELDS = ('Slips', 'If', 'Then', 'Section', 'Pages')
def load(s):
    """words.md: header lines, then '# Quick glance' or '# Section name', then '## Card name' with its text and fields."""
    f = LIB / s / 'words.md'
    if not f.exists(): die(f'There is no {f}')
    t = re.sub(r'<!--.*?-->', '', f.read_text(), flags=re.S); blocks = re.split(r'\n(?=#{1,2} )', '\n' + t); P = dict(slug=s, dir=LIB / s, groups=[])
    for l in blocks[0].splitlines():
        k, c, v = l.partition(': ')
        if c: P[k.strip().lower()] = v.strip()
    for b in blocks[1:]:
        head, *ls = [l.strip() for l in b.strip().splitlines() if l.strip()]
        if head.startswith('# '): P['groups'].append(dict(name=head[2:].strip(), cards=[])); continue
        c = dict(name=head[3:].strip(), text='', slips=[], ifs=[], then='', pages=[], ours=False, section=None); c['id'] = slug(c['name']); L = []
        for l in ls: # a field may run over several lines
            if L and L[-1].split(':')[0] in FIELDS and l.split(':')[0] not in FIELDS: L[-1] += ' ' + l
            else: L.append(l)
        for l in L:
            k, _, v = l.partition(':'); v = v.strip()
            if k == 'Slips': c['slips'] = [x.strip() for x in v.split('|')]
            elif k == 'If': c['ifs'].append(v)
            elif k == 'Then': c['then'] = v
            elif k == 'Section': c['section'] = v
            elif k == 'Pages': c['ours'] = '+ ours' in v; c['reading'] = '+ our reading' in v; c['pages'] = re.findall(r'\d+', v)
            else: c['text'] = (c['text'] + ' ' + l).strip()
        if not P['groups']: die(f'{s}: the card “{c["name"]}” comes before any # heading')
        P['groups'][-1]['cards'].append(c)
    return P
def cards(P): return [c for g in P['groups'] for c in g['cards']]
def papers(): return sorted((load(f.parent.name) for f in LIB.glob('*/words.md')), key=lambda P: (P.get('added', ''), P['slug']))
def ideas(P):
    """ideas.md: '- Card name | pages | what it claims | how it works', one line each."""
    f = P['dir'] / 'ideas.md'; out = []
    for l in f.read_text().splitlines() if f.exists() else []:
        if l.startswith('- '):
            x = [y.strip() for y in l[2:].split('|')]
            if len(x) != 4: die(f'{f}: this line needs four parts: {l}')
            out.append(dict(name=x[0], id=slug(x[0]), pages=x[1], claim=x[2], how=x[3]))
    return out
def pictures(P):
    """pictures.txt: 'Card name | what to draw | what the picture shows, for readers who cannot see it'."""
    f = P['dir'] / 'pictures.txt'
    return {slug(x[0]): dict(draw=x[1].strip(), alt=x[2].strip()) for l in (f.read_text().splitlines() if f.exists() else []) if len(x := l.split('|')) == 3 and x[0].strip()}
def picture(P, i):
    for d in [P['dir'] / 'pictures', *([P['dir'] / P['pictures']] if 'pictures' in P else [])]:
        if (d / f'{i}.png').exists(): return d / f'{i}.png'
def words(t): return len(t.split())
def states(c): return [c['text']] + [f'{i} {c["then"]}' for i in c['ifs']]

# ---- Links: links.json holds each link once; both papers show it
KINDS = {'same idea': 'The same idea: {a} and {b}', 'supports': '{a} supports {b}', 'disagrees': '{a} and {b} disagree', 'builds on': '{a} builds on {b}', 'example': '{a} is an example of {b}', 'limits': '{a} shows a limit of {b}'} # a and b as in links.json
def relation(l, Ps):
    n = lambda e: '“' + next(i['name'] for i in ideas(Ps[e.split('#')[0]]) if i['id'] == e.split('#')[1]) + '”'; return E(KINDS[l['kind']].format(a=n(l['a']), b=n(l['b'])))
def whose(l): return ('The connection is ours; neither author makes it.' if l['whose'] == 'ours' else 'The authors make this connection themselves.') + ('' if l['status'] == 'approved' else ' <b>Proposed: not yet approved.</b>')
def links(approved=False):
    f = LIB / 'links.json'; L = json.loads(f.read_text()) if f.exists() else []
    return [l for l in L if (l.get('status') == 'approved' if approved else l.get('status') != 'rejected')]
def check_links(approved=False, only=None):
    bad = []; Ps = {P['slug']: P for P in papers()}; ids = set(); ends = set()
    for l in links(approved):
        if only and only not in (l.get('a', '').split('#')[0], l.get('b', '').split('#')[0]): continue
        n = l.get('id', '?')
        for k in ('id', 'a', 'b', 'kind', 'title', 'text', 'whose', 'why', 'status'):
            if not l.get(k): bad.append(f'{n}: nothing under “{k}”')
        if any(b.startswith(f'{n}: nothing') for b in bad): continue
        if n in ids or slug(n) != n: bad.append(f'{n}: the id must be unique, in small letters and hyphens')
        ids.add(n)
        if l['kind'] not in KINDS: bad.append(f'{n}: kind must be one of {", ".join(KINDS)}')
        if l['whose'] not in ('ours', 'authors'): bad.append(f'{n}: whose must be ours or authors')
        if l['status'] not in ('proposed', 'approved'): bad.append(f'{n}: status must be proposed, approved or rejected')
        if words(l['text']) > MAX: bad.append(f'{n}: {words(l["text"])} words on the bridge')
        if l['a'].split('#')[0] == l['b'].split('#')[0]: bad.append(f'{n}: both ends are in the same paper')
        for e in (l['a'], l['b']):
            p, _, c = e.partition('#')
            if p not in Ps: bad.append(f'{n}: no paper called {p}')
            elif c not in {i['id'] for i in ideas(Ps[p])}: bad.append(f'{n}: {p} has no idea on a card called {c}')
            elif not picture(Ps[p], c): bad.append(f'{n}: no picture for {e}')
            if e in ends: bad.append(f'{n}: {e} already carries another link; a card shows one')
            ends.add(e)
    return bad

# ---- Checking the words
def undescribed(P): pic = pictures(P); return [c['name'] for c in cards(P) if c['id'] not in pic]
def check(P):
    bad, seen = [], set(); s = P['slug']
    for k in ('title', 'by', 'kind', 'link', 'hook', 'line', 'added', 'status'):
        if not P.get(k): bad.append(f'header: “{k.capitalize()}” is missing')
    if P.get('status') not in ('draft', 'approved', None): bad.append('header: Status must be draft or approved, in small letters')
    if not P.get('link', '').startswith('http'): bad.append('header: Link must start with http')
    if 'page link' in P and not P['page link'].startswith('http'): bad.append('header: Page link must start with http')
    if P.get('kind') not in ('paper', 'essay', 'report', 'book', None): bad.append('header: Kind must be paper, essay, report or book')
    if 'cover' in P and 'built' not in P and slug(P['cover']) not in {c['id'] for c in cards(P)}: bad.append(f'header: Cover names no card: {P["cover"]}')
    if 'built' in P: I = ideas(P); return bad + ([] if I else ['ideas.md is empty'])
    pic = pictures(P); C = cards(P); G = P['groups']; f = P['dir'] / 'pictures.txt'
    bad += [f'pictures.txt: this line needs three parts: {l[:60]}' for l in (f.read_text().splitlines() if f.exists() else []) if l.strip() and len(l.split('|')) != 3]
    if not G or G[0]['name'] != 'Quick glance': bad.append('the first # heading must be “Quick glance”')
    elif not 4 <= len(G[0]['cards']) <= 8: bad.append(f'the quick glance has {len(G[0]["cards"])} cards; aim for 5 to 7')
    for g in G[1:]:
        if len(g['cards']) > 15: bad.append(f'section “{g["name"]}” has {len(g["cards"])} cards; split it')
    names = {g['name'] for g in G[1:]}
    for c in C:
        n = c['name']
        if c['id'] in seen: bad.append(f'{n}: two cards share this name')
        seen.add(c['id'])
        for t in states(c):
            if words(t) > MAX: bad.append(f'{n}: {words(t)} words: {t[:60]}...')
        if not c['text']: bad.append(f'{n}: no words')
        if TAKEN.match(c['id']): bad.append(f'{n}: the page uses this name itself, or it has no plain letters; choose another')
        if words(n) > 6: bad.append(f'{n}: the name is long; use 2 to 5 words')
        if len(c['slips']) != len(c['ifs']): bad.append(f'{n}: {len(c["slips"])} answers offered, {len(c["ifs"])} answered')
        if c['slips'] and (len(c['slips']) > 4 or not c['then']): bad.append(f'{n}: a guess needs at most 4 answers, and a Then line')
        if not c['pages']: bad.append(f'{n}: no Pages line')
        if c['section'] and c['section'] not in names: bad.append(f'{n}: no section called {c["section"]}')
    for i in ideas(P):
        if i['id'] not in seen: bad.append(f'ideas.md: no card called {i["name"]}')
    if not ideas(P): bad.append('ideas.md is empty, so nothing can link here')
    return bad

# ---- Pictures
HEAD = '''$imagegen Make ONE landscape 3:2 image with your built-in image generation tool, then save the original output to the exact path given. Do not draw it with code. Edit no other file. If the tool is unavailable, stop and say so. The attached pictures are the STYLE and CHARACTER reference: fine-line engraved ink drawing, dark brown-black ink, hatching, very sparse flat colour, and this exact small boxy robot with a round-topped antenna whenever a robot is asked for (draw no robot otherwise). Pure white background, no frame, no paper texture, no scenery beyond what is described. No words, letters or numbers anywhere, unless the description asks for them. Bold and simple enough to read at the width of a phone. Keep separate things apart with clear white space between them.'''
def draw(P, only):
    out = P['dir'] / 'pictures'; out.mkdir(exist_ok=True); only = {slug(o) for o in only}
    todo = [(i, p) for i, p in pictures(P).items() if (i in only if only else not (out / f'{i}.png').exists())]
    def one(x):
        i, p = x; f = out / f'{i}.png'; before = f.stat().st_mtime if f.exists() else 0
        r = subprocess.run(['codex', 'exec', '--skip-git-repo-check', '-i', str(SKILL / 'assets/style-1.png'), '-i', str(SKILL / 'assets/style-2.png'), '-s', 'workspace-write', '-C', str(out), '-'], input=f'{HEAD}\n{p["draw"]}\nSave the PNG to: {f} . Reply with the path only.', capture_output=True, text=True)
        ok = f.exists() and f.stat().st_mtime > before; return i, 'drawn' if ok else 'FAILED ' + (r.stdout + r.stderr)[-300:]
    with ThreadPoolExecutor(5) as ex:
        for r in ex.map(one, todo): print(*r, flush=True)
def pack(p): # on plain white, 860 across; the page blends the white into its paper
    K = LIB / '.cache'; K.mkdir(exist_ok=True); b = p.read_bytes(); f = K / (hashlib.sha1(b + b'860-75').hexdigest()[:16] + '.webp')
    if not f.exists():
        from PIL import Image, ImageOps; import numpy as np
        a = np.asarray(ImageOps.pad(Image.open(p).convert('RGB'), (860, 573), Image.LANCZOS, color='white')).copy(); a[a.min(-1) > 240] = 255
        o = io.BytesIO(); Image.fromarray(a).save(o, 'WEBP', quality=75, method=5); f.write_bytes(o.getvalue())
    return f.read_bytes()
BLANK = b'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 3 2"><path d="M.1.1h2.8v1.8H.1z" fill="none" stroke="#c9b28a" stroke-width=".02" stroke-dasharray=".08"/></svg>'

# ---- Building
AR = '<svg viewBox="0 0 46 22" aria-hidden="true"><path d="M3 12c9-4 22-5 37-1M32 4c3 3 6 5 9 7-4 2-7 4-9 8"/></svg>'
STRING = '<svg viewBox="0 0 52 36" aria-hidden="true"><path d="M47 18C34 4 14 2 6 10s0 20 12 18 20-6 29-10"/></svg>'
LENS = '<svg viewBox="0 0 26 26" aria-hidden="true"><circle cx="11" cy="11" r="7.5"/><path d="M16.5 16.5l6.5 6.5M11 7.8v6.4M7.8 11h6.4"/></svg>'
TICK = '<svg class="tick" viewBox="0 0 24 24" aria-hidden="true"><path d="M5 13c2 2 3 4 4 6 2-6 5-11 10-15"/></svg>'
def source(P, c):
    w = E(P.get('page word', 'page')); u = P.get('page link', P['link']); a = lambda n, t, k='': f'<a{k} href="{E(u.replace("{n}", n))}" target="_blank" rel="noopener">{t}</a>'
    who = 'Our example. ' if c['ours'] else 'Partly our reading. ' if c.get('reading') else ''; kind = E(P['kind'])
    if len(c['pages']) == 1: return f'<span class="src">{who}{a(c["pages"][0], f"The {kind}, {w} {c["pages"][0]}")}</span>'
    return f'<span class="src">{who}The {kind}, {w}s ' + ', '.join(a(n, n, f' class="num" aria-label="{w} {n}"') for n in c['pages']) + '</span>'
def meets(P, L, Ps):
    """Every link that touches this paper: (link, our idea, the other paper, its idea)"""
    for l in L:
        for x, y in ((l['a'], l['b']), (l['b'], l['a'])):
            if x.split('#')[0] == P['slug']:
                Q = Ps[y.split('#')[0]]; f = lambda R, e: next(i for i in ideas(R) if i['id'] == e.split('#')[1]); yield l, f(P, x), Q, f(Q, y)
def page(P, put, href, L, Ps, title=None, head=''):
    """put(png or None) gives an address for a picture; href(paper) gives the address of a paper's page."""
    G = P['groups']; pic = pictures(P); M = list(meets(P, L, Ps)); hang = {}
    for m in M: hang.setdefault(m[1]['id'], []).append(m)
    view = lambda n: 'quick' if n == 0 else f's{n}'; img = lambda Q, i: put(picture(Q, i))
    def one(n, k, c):
        g = G[n]['cards']; tail = ''
        if c['section']: s = next(j for j, x in enumerate(G) if x['name'] == c['section']); tail += f'<button class="closer" data-to="s{s}">{LENS}<span>Look closer: {len(G[s]["cards"])} cards</span></button>'
        for l, _, Q, i in hang.get(c['id'], [])[:1]: tail += f'<button class="tag" data-to="meets-{l["id"]}">{STRING}<img loading="lazy" src="{img(Q, i["id"])}" alt=""><span>Meets {"another" if Q["kind"] == P["kind"] else "an" if Q["kind"][0] in "aeiou" else "a"} {E(Q["kind"])}: {E(i["name"])}</span></button>'
        if k + 1 < len(g): tail += f'<button class="next"><span>{E(g[k + 1]["name"])}</span>{AR}</button>'
        elif n and n + 1 < len(G): tail += f'<button class="next onward" data-to="s{n + 1}"><span>{E(G[n + 1]["name"])}</span>{AR}</button>'
        else: tail += f'<button class="next onward" data-to="all"><span>See all the cards</span>{AR}</button>'
        back = f'<button class="prev" aria-label="Back to {E(g[k - 1]["name"])}">{AR}</button>' if k else f'<button class="prev" aria-label="Back">{AR}<span>Back</span></button>' if n else ''
        foot = f'<div class="foot">%s{source(P, c)}{back}</div>'; tight = c['section'] or c['id'] in hang
        top = f'<section class="card{" ask" if c["slips"] else ""}{" tight" if tight else ""}" id="{c["id"]}" aria-labelledby="h-{c["id"]}">\n<div class="scene"><img class="tint" loading="lazy" decoding="async" src="{img(P, c["id"])}" alt="{E(pic.get(c["id"], {}).get("alt", ""))}"></div>\n<h2 id="h-{c["id"]}" tabindex="-1">{E(c["name"])}</h2>\n'
        if not c['slips']: return top + f'<div class="body"><p class="words">{E(c["text"])}</p><div class="acts">{tail}{foot % ""}</div></div>\n</section>\n'
        slips = ''.join(f'<button class="slip plain" data-guess="{j}"><span>{E(t)}</span></button>' for j, t in enumerate(c['slips']))
        return top + f'<div class="body before"><p class="words">{E(c["text"])}</p><div class="acts">{slips}{foot % ""}</div></div>\n<div class="body after" hidden><p class="words" tabindex="-1"></p><div class="acts">{tail}{foot % "<button class=quiet>Change my guess</button>".replace("quiet", chr(34) + "quiet change" + chr(34))}</div></div>\n</section>\n'
    body = ''.join(f'<div class="deck" id="{view(n)}" data-label="{E(g["name"])}" hidden>\n{"".join(one(n, k, c) for k, c in enumerate(g["cards"]))}</div>\n' for n, g in enumerate(G))
    for l, i, Q, j in M:
        fig = lambda R, x: f'<figure><span class="pic"><img loading="lazy" src="{img(R, x["id"])}" alt=""></span><figcaption><b>{E(x["name"])}</b>{E(R["by"])}</figcaption></figure>'
        body += (f'<section class="card single bridge" id="meets-{l["id"]}" hidden>\n<h1 tabindex="-1">{E(l["title"])}</h1>\n<div class="pair">{fig(P, i)}{fig(Q, j)}</div>\n<div class="body"><p class="words">{E(l["text"])}</p><div class="acts">'
                 f'<a class="tag" href="{href(Q)}#{j["id"]}">{STRING}<img loading="lazy" src="{img(Q, j["id"])}" alt=""><span>Go to “{E(j["name"])}”</span></a><button class="closer" data-go="{i["id"]}">{AR.replace("<svg", "<svg style=" + chr(34) + "transform:scaleX(-1);width:40px" + chr(34))}<span>Back to “{E(i["name"])}”</span></button>'
                 f'<p class="meta">{relation(l, Ps)}. {whose(l)}</p></div></div>\n</section>\n')
    mini = lambda P, c: f'<button class="mini" data-go="{c["id"]}"><span class="pic"><img loading="lazy" src="{img(P, c["id"])}" alt="">{TICK}</span><span>{E(c["name"])}</span></button>'
    body += f'<section class="card single" id="all" hidden>\n<h1 tabindex="-1">{E(P["title"])}</h1>\n<p class="sub">{E(P["by"])}. <a href="{E(P["link"])}" target="_blank" rel="noopener">Read the {E(P["kind"])}</a></p>\n' + ''.join(f'<h2>{E(g["name"])}</h2><div class="minis">{"".join(mini(P, c) for c in g["cards"])}</div>' for g in G)
    if M: body += '<h2>Where it meets other work</h2><div class="minis">' + ''.join(f'<button class="mini" data-to="meets-{l["id"]}"><span class="pic"><img loading="lazy" src="{img(Q, j["id"])}" alt=""></span><span>{E(l["title"])}</span></button>' for l, i, Q, j in M) + '</div>'
    if head: body += '<p class="meta"><a href="../">All our explainers</a></p>' + credit()
    body += f'<div id="about"><h2>About these cards</h2><p>{E(P.get("about", f"Written with an AI, Claude, from the {P["kind"]} itself. The pictures and the examples marked “Our example” are our own reading of it. The {P["kind"]} says more, and says it more carefully."))}</p></div>\n</section>\n'
    more = {c['id']: dict(ifs=c['ifs'], then=c['then']) for c in cards(P) if c['slips']}; j = lambda x: json.dumps(x, ensure_ascii=False).replace('</', '<\\/')
    t = (SKILL / 'assets/page.html').read_text()
    for k, v in dict(CSS=(SKILL / 'assets/look.css').read_text(), MORE=j(more), ID=j(P['slug']), NAME=j(P['title']), TITLE=E(title or P['title']), BODY=body).items(): t = t.replace(f'[[{k}]]', v)
    return t.replace('</title>', '</title>\n' + head, 1)
def local(Q, P): return os.path.relpath(P['dir'] / P['built'] if 'built' in P else P['dir'] / f'{P["slug"]}.html', Q['dir'])
def build(s, draft=False):
    P = load(s); bad = check(P) + check_links(only=s) + [f'{n}: no line in pictures.txt' for n in undescribed(P)]
    if 'built' in P: die(f'{s} has its own page and its own builder: {P["built"]}')
    if not draft: bad += [f'{c["name"]}: no picture; run draw' for c in cards(P) if not picture(P, c['id'])]
    if bad and not draft: die('Not built. Fix these first, or use --draft:', *bad)
    put = lambda p: 'data:image/webp;base64,' + base64.b64encode(pack(p)).decode() if p else 'data:image/svg+xml;base64,' + base64.b64encode(BLANK).decode()
    out = P['dir'] / f'{s}.html'; out.write_text(page(P, put, lambda Q: local(P, Q), links(), {p['slug']: p for p in papers()})); print(out, f'{out.stat().st_size // 1024} KB', *(['with these left to fix:', *bad] if bad else []), sep='\n')

# ---- The web version
FULL = """<style>.which{font-size:.875rem;line-height:1.3;color:var(--soft);margin:0 0 -.5rem}@media(max-width:359px),(max-height:640px){.which{display:none}}#full{position:fixed;top:8px;right:20px;z-index:4;height:44px;padding:0 6px;font:inherit;font-size:.875rem;color:var(--soft);background:none;border:0;text-decoration:underline;text-underline-offset:3px;cursor:pointer}@media(max-width:899px){#full{display:none}}</style>
<script>if(document.fullscreenEnabled&&matchMedia('(hover:hover) and (pointer:fine)').matches){const b=document.createElement('button');b.id='full';const say=()=>b.textContent=document.fullscreenElement?'Leave full screen':'Full screen';say();b.onclick=()=>document.fullscreenElement?document.exitFullscreen():document.documentElement.requestFullscreen();document.addEventListener('fullscreenchange',say);document.querySelector('header').after(b)}</script>
"""
def welcome(t, P):
    """What a stranger needs on the first card: which paper this is, and where to read about the cards. Full screen, for a computer."""
    a = t.index('id="quick"'); z = t.index('</section>', a); c = t[a:z]
    c = re.sub(r'(<h2 )', lambda m: f'<p class="which">The {E(P["kind"])}: {E(P["title"])}</p>\n' + m[1], c, count=1)
    if about(): k = c.rindex('<div class="foot">'); e = c.index('</div>', k); c = c[:e] + '<a href="../about/" style="color:var(--soft);font-size:.875rem;padding:12px 0;text-underline-offset:3px">What is this?</a>' + c[e:]
    return (t[:a] + c + t[z:]).replace('</body>', FULL + '</body>')
def about(): f = LIB / 'about.md'; return f.read_text() if f.exists() else ''
def about_page(out, site, cover):
    """about.md: Title and Line, then ## headings, paragraphs, - lists and [links](address). A link alone on its line stands out."""
    head, body = about().split('\n\n', 1); H = dict(x.split(': ', 1) for x in head.splitlines()); d = out / 'about'; d.mkdir()
    ok = lambda u: u if re.match(r'https?://|mailto:', u) else '../' + u.lstrip('/') if not re.match(r'\w+:', u) else die(f'about.md: odd link {u}')
    ln = lambda x: re.sub(r'\[([^]]+)\]\(([^)\s]+)\)', lambda m: f'<a href="{ok(m[2])}">{m[1]}</a>', E(x)); h = ''
    for b in re.split(r'\n\s*\n', body.strip()):
        for x in re.split(r'(?m)^(## .*)$', b):
            x = x.strip()
            if x.startswith('## '): h += f'<h2>{E(x[3:])}</h2>'
            elif x.startswith('- '): h += '<ul>' + ''.join(f'<li>{ln(y[2:])}</li>' for y in x.splitlines()) + '</ul>'
            elif x: h += f'<p{" class=go" if re.fullmatch(r"\[[^]]+\]\([^)]+\)", x) else ""}>{ln(" ".join(x.splitlines()))}</p>'
    url = f'{site.rstrip("/")}/about/'; css = '<style>.words-page{max-width:640px}.words-page p,.words-page li{font-size:1.06rem;line-height:1.45;margin:0 0 .7rem}section#all.words-page h2{font-size:1.3rem;margin:1.5rem 0 .3rem}.words-page ul{margin:0;padding-left:1.1rem}.words-page a{color:inherit;text-underline-offset:3px}.words-page .go a{display:inline-block;padding:10px 0;font-weight:700;text-decoration-color:var(--red,#b8321f);text-decoration-thickness:2px}</style>'
    (d / 'index.html').write_text(SHELL(H['Title'], tags(url, H['Title'], H['Line']) + css, f'<section class="card single words-page" id="all"><h1>{E(H["Title"])}</h1>{h}<p><a href="../">All the papers</a></p></section>')); preview(cover, d / 'preview.jpg')
def tags(url, t, d): return f'<link rel="canonical" href="{url}"><meta name="description" content="{E(d)}"><meta property="og:type" content="article"><meta property="og:url" content="{url}"><meta property="og:title" content="{E(t)}"><meta property="og:description" content="{E(d)}"><meta property="og:image" content="{url}preview.jpg"><meta property="og:image:width" content="1200"><meta property="og:image:height" content="630"><meta name="twitter:card" content="summary_large_image">\n'
def preview(png, out): # what WhatsApp shows: 1200 by 630, on the cards' paper, under 300 KB
    from PIL import Image, ImageChops
    im = Image.open(png).convert('RGB'); im.thumbnail((1080, 590)); p = Image.new('RGB', (1200, 630), 'white'); p.paste(im, ((1200 - im.width) // 2, (630 - im.height) // 2))
    ImageChops.multiply(Image.new('RGB', p.size, '#f7eed9'), p).save(out, quality=84); assert out.stat().st_size < 300_000
def adopt(P, out, url, L, Ps):
    """A page with its own builder: lift its pictures out, load them late, and add the links to its source lines."""
    img = out / 'img'; keep = {}
    def lift(m): b = base64.b64decode(m[2]); n = hashlib.sha1(b).hexdigest()[:12] + '.' + m[1]; keep[n] = b; return 'img/' + n
    t = re.sub(r'data:image/(webp|png|jpeg);base64,([A-Za-z0-9+/=]+)', lift, (P['dir'] / P['built']).read_text()); t = re.sub(r'<img (?![^>]*loading=)', '<img loading="lazy" decoding="async" ', t)
    for l, i, Q, j in meets(P, L, Ps):
        a = re.search(r'<h[12][^>]*>(?:' + re.escape(i['name']) + '|' + re.escape(E(i['name'])) + ')</h[12]>', t) or die(f'{P["slug"]}: no card named {i["name"]} on its page'); z = t.index('</section>', a.end()); part = t[a.end():z]
        at = part.rfind('<span class="src">'); end = part.find('</span>', at) # the last one: on a guess, the line under the answer
        if at < 0: die(f'{i["name"]}: no source line to hang the link on')
        part = part[:end] + f' <a style="white-space:nowrap" href="../meets/{l["id"]}/">Meets “{E(j["name"])}”</a>' + part[end:]
        t = t[:a.end()] + part + t[z:]
    for n, b in keep.items(): (img / n).write_bytes(b)
    w, u = ('What is this?', '../about/') if about() else ('Make your own cards', config().get('skill')); st = 'style="color:inherit;display:inline-block;padding:12px 0"'
    t = re.sub(r'(<div id="about">.*?</p>)', lambda m: m[1] + f'<p><a href="../" {st}>More papers</a>' + (f' &nbsp;&nbsp;<a href="{E(u)}" {st}>{w}</a>' if u else '') + '</p>', t, count=1, flags=re.S)
    if u: t = t.replace('<h2>Section by section</h2>', f'<h2 style="display:flex;justify-content:space-between;align-items:baseline">Section by section<a href="{E(u)}" style="color:var(--soft);font-weight:400;font-size:.875rem;padding:12px 0;margin:-12px 0;text-underline-offset:3px">{w}</a></h2>')
    return re.sub(r'<title>.*?</title>', lambda m: f'<title>{E(P["hook"])}</title>\n' + tags(url, P['hook'], P.get('line', '')), t, count=1, flags=re.S)
def web(goal, every=False):
    if goal.startswith('-'): die('web needs a folder name first')
    goal = pathlib.Path(goal).resolve(); mark = 'made-by-fwaat.txt'; Ps = [P for P in papers() if every or P.get('status') == 'approved']; by = {P['slug']: P for P in Ps}; bad = check_links(not every); site = config().get('site')
    if not Ps: die('No paper is approved, so there is nothing to publish')
    ours = set((goal / mark).read_text().splitlines()) if (goal / mark).exists() else set()
    strange = [str(f.relative_to(goal)) for f in goal.rglob('*') if not f.is_dir() and str(f.relative_to(goal)) not in ours | {mark} and f.name != '.DS_Store'] if goal.exists() else []
    if strange: die(f'Nothing written: {goal} holds files this command did not make, and it replaces the whole folder. Move them or give another folder:', *strange[:5])
    if not site: die('library.json needs “site”, the address the pages will live at')
    L = [l for l in links(not every) if l['a'].split('#')[0] in by and l['b'].split('#')[0] in by]
    for P in Ps: bad += [f'{P["slug"]}: {b}' for b in check(P) + [f'{n}: no line in pictures.txt' for n in undescribed(P)]] + ([] if 'built' in P else [f'{P["slug"]}: {c["name"]}: no picture' for c in cards(P) if not picture(P, c['id'])])
    for P in Ps:
        if not (picture(P, slug(P['cover'])) if 'cover' in P else picture(P, cards(P)[0]['id'])): bad.append(f'{P["slug"]}: no picture for the cover')
    if bad: die('Nothing written. Fix these first:', *bad)
    goal.parent.mkdir(parents=True, exist_ok=True); out = pathlib.Path(tempfile.mkdtemp(prefix='fwaat-', dir=goal.parent)); out.chmod(0o755)
    for P in Ps:
        d = out / P['slug']; (d / 'img').mkdir(parents=True, exist_ok=True); url = f'{site.rstrip("/")}/{P["slug"]}/'
        def put(p):
            if not p: return 'data:image/svg+xml;base64,' + base64.b64encode(BLANK).decode()
            b = pack(p); n = hashlib.sha1(b).hexdigest()[:12] + '.webp'; (d / 'img' / n).write_bytes(b); return 'img/' + n
        if 'built' in P: t = adopt(P, d, url, L, by)
        else: t = page(P, put, lambda Q: f'../{Q["slug"]}/', L, by, P['hook'], tags(url, P['hook'], P.get('line', '')))
        t = welcome(t, P)
        if P.get('status') != 'approved': t = t.replace('<main', '<p style="margin:0;padding:6px 20px;background:#b8321f;color:#fff;font-size:.875rem">Draft: not approved, do not share</p>\n<main', 1)
        (d / 'index.html').write_text(t); cover = picture(P, slug(P['cover'])) if 'cover' in P else picture(P, cards(P)[0]['id']); preview(cover, d / 'preview.jpg')
        print(P['slug'], f'page {len(t) // 1024} KB,', len(list((d / 'img').iterdir())), 'pictures')
    for l in L: bridge(out, l, by, site)
    if about(): about_page(out, site, cover)
    shelf(out, Ps, L, by, site); (out / mark).write_text('\n'.join(str(f.relative_to(out)) for f in sorted(out.rglob('*')) if f.is_file()) + '\n')
    if goal.exists(): shutil.rmtree(goal)
    out.rename(goal)
SHELL = lambda t, tags, body: f'<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover"><meta name="theme-color" content="#e7d7b6"><title>{E(t)}</title>{tags}<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Averia+Serif+Libre:wght@400;700&display=swap"><style>{(SKILL / "assets/look.css").read_text()}</style></head><body data-view="all"><main style="padding-top:12px">{body}</main></body></html>'
def ends(l, by): return [(by[e.split('#')[0]], next(i for i in ideas(by[e.split('#')[0]]) if i['id'] == e.split('#')[1])) for e in (l['a'], l['b'])]
def bridge(out, l, by, site):
    """A link has a page of its own too: it reads the same from either side, and can be sent to someone."""
    d = out / 'meets' / l['id']; d.mkdir(parents=True); X = ends(l, by); url = f'{site.rstrip("/")}/meets/{l["id"]}/'
    for k, (P, i) in enumerate(X): (d / f'{k}.webp').write_bytes(pack(picture(P, i['id'])))
    fig = ''.join(f'<figure><span class="pic"><img src="{k}.webp" alt=""></span><figcaption><b>{E(i["name"])}</b>{E(P["by"])}</figcaption></figure>' for k, (P, i) in enumerate(X))
    go = ''.join(f'<a class="tag" href="../../{P["slug"]}/#{i["id"]}">{STRING}<img src="{k}.webp" alt=""><span>Go to “{E(i["name"])}”</span></a>' for k, (P, i) in enumerate(X))
    (d / 'index.html').write_text(SHELL(l['title'], tags(url, l['title'], l['text']), f'<section class="card single bridge"><h1>{E(l["title"])}</h1><div class="pair">{fig}</div><div class="body"><p class="words">{E(l["text"])}</p><div class="acts">{go}<p class="meta">{relation(l, by)}. {whose(l)}</p><p class="meta"><a href="../../">All our explainers</a></p></div></div></section>'))
    preview(picture(X[1][0], X[1][1]['id']), d / 'preview.jpg')
def shelf(out, Ps, L, by, site):
    row = lambda P: f'<li><a class="sec wide" href="{P["slug"]}/"><span class="pic"><img src="{P["slug"]}/preview.jpg" alt=""></span><span>{E(P["hook"])}<small>{"" if P.get("status") == "approved" else "DRAFT. "}{E(P["title"])}. {E(P["by"])}</small></span></a></li>'
    link = lambda l: f'<li><a class="sec" href="meets/{l["id"]}/"><span><b>{E(l["title"])}</b></span><small>{relation(l, by)}</small></a></li>'
    t, d = 'fwaat: papers, fifty words at a time', 'Picture cards for reading research on your phone.'
    body = f'<section class="card single shelf" id="all"><h1>Papers, fifty words at a time</h1><p class="sub">{d}</p><ol>{"".join(map(row, reversed(Ps)))}</ol>' + (f'<h2>Where they meet</h2><ol>{"".join(map(link, L))}</ol>' if L else '') + credit().replace('../about', 'about') + '</section>'
    (out / 'index.html').write_text(SHELL(t, tags(site.rstrip('/') + '/', t, d), body))
    preview(picture(Ps[-1], slug(Ps[-1]['cover'])) if 'cover' in Ps[-1] else picture(Ps[-1], cards(Ps[-1])[0]['id']), out / 'preview.jpg'); print('shelf:', len(Ps), 'papers,', len(L), 'links')

START = '''Title: {t}
By: Surname and others, year
Kind: paper
Link: https://
Page link: https://arxiv.org/pdf/0000.00000#page={{n}}   <!-- delete if pages can't be linked; for numbered parts add: Page word: part -->
Hook: One question a stranger would tap on
Line: One line under the hook, for the WhatsApp preview
Cover: Name of the card whose picture stands for the paper
Added: YYYY-MM-DD
Status: draft

# Quick glance

## Card name
At most fifty words.
Pages: 1
'''
def rename(P, old, new):
    a, b = slug(old), slug(new); C = {c['name']: c for c in cards(P)}
    if old not in C: die(f'No card called {old}')
    if b in {c['id'] for c in cards(P)} - {a} or TAKEN.match(b): die(f'The name {new} is taken')
    if a != b and (P['dir'] / f'pictures/{b}.png').exists(): die(f'pictures/{b}.png is already there; move it first')
    f = P['dir'] / 'words.md'; f.write_text(re.sub(r'(?m)^(## |Cover: )' + re.escape(old) + r'\s*$', lambda m: m[1] + new, f.read_text()))
    f = P['dir'] / 'ideas.md'; f.write_text(re.sub(r'(?m)^- ' + re.escape(old) + r' \|', lambda m: f'- {new} |', f.read_text())); f = P['dir'] / 'pictures.txt'; f.write_text(re.sub(r'(?m)^' + re.escape(old) + r' \|', lambda m: f'{new} |', f.read_text()))
    f = LIB / 'links.json'; f.exists() and f.write_text(f.read_text().replace(f'"{P["slug"]}#{a}"', f'"{P["slug"]}#{b}"')); p = P['dir'] / f'pictures/{a}.png'; p.exists() and p.rename(p.with_name(f'{b}.png'))
def main(a):
    if not a or a[0] in ('-h', '--help'): print(__doc__); return
    c, *r = a
    if c in ('new', 'words', 'draw', 'build', 'web') and not r: die(f'{c} needs a name after it', __doc__)
    if c == 'new':
        d = LIB / r[0]; slug(r[0]) == r[0] or die('Use small letters and hyphens'); d.exists() and die(f'{d} is already there'); (d / 'pictures').mkdir(parents=True); (d / 'words.md').write_text(START.format(t=r[0])); (d / 'ideas.md').write_text('Card name | pages | what it claims | how it works\n'); (d / 'pictures.txt').write_text(''); print(d)
    elif c == 'words':
        P = load(r[0]); bad = check(P); C = cards(P); print(len(C), 'cards,', sum(bool(x['slips']) for x in C), 'guesses,', max(0, len(P['groups']) - 1), 'sections'); [print(f'{max(map(words, states(x))):4} {x["name"]}') for x in C]; print(*bad or ['All good'], sep='\n'); u = undescribed(P); u and print('Still to describe in pictures.txt:', ', '.join(u)); sys.exit(bool(bad))
    elif c == 'draw': draw(load(r[0]), r[1:])
    elif c == 'rename' and len(r) != 3: die('rename needs the paper, the old name and the new name')
    elif c == 'rename': rename(load(r[0]), r[1], r[2])
    elif c == 'build': build(r[0], '--draft' in r)
    elif c == 'ideas':
        for P in papers():
            if P['slug'] not in r: print(f'\n{P["slug"]}: {P["title"]} ({P["by"]})'); [print(f'  {P["slug"]}#{i["id"]} | p. {i["pages"]} | {i["claim"]} | {i["how"]}') for i in ideas(P)]
    elif c == 'links':
        for l in links(): print(f'{l["status"]:9} {l["kind"]:10} {l["a"]} <-> {l["b"]}\n          {l["text"]}')
        bad = check_links(); print(*bad or ['All good'], sep='\n'); sys.exit(bool(bad))
    elif c == 'web': web(r[0], '--all' in r)
    else: die(__doc__)
if __name__ == '__main__': main(sys.argv[1:])
