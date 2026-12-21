"""Builds a toy library of two papers and one link, then checks what the tool accepts, refuses and publishes."""
import json, os, pathlib, shutil, subprocess, sys
import pytest
S = pathlib.Path(__file__).parents[1] / 'skill/fwaat'
W = 'word ' * 48
def paper(d, s):
    d.mkdir(); (d / 'pictures').mkdir(); names = [f'Card {k} {s}' for k in range(5)]
    (d / 'words.md').write_text(f'Title: Paper {s}\nBy: Someone, 2020\nKind: paper\nLink: https://example.org/{s}\nHook: Hook {s}?\nLine: A line\nAdded: 2026-01-01\nStatus: approved\n\n# Quick glance\n' + ''.join(f'\n## {n}\n{W}\nPages: 2\n' for n in names))
    (d / 'pictures.txt').write_text(''.join(f'{n} | draw | alt\n' for n in names)); (d / 'ideas.md').write_text(f'- Card 1 {s} | 2 | claim | how\n')
    for n in names: shutil.copy(S / 'assets/style-1.png', d / 'pictures' / (n.lower().replace(' ', '-') + '.png'))
@pytest.fixture
def lib(tmp_path):
    for s in 'ab': paper(tmp_path / s, s)
    (tmp_path / 'library.json').write_text('{"site": "https://example.org/x"}'); link(tmp_path); return tmp_path
def link(lib, **k): (lib / 'links.json').write_text(json.dumps([dict(id='one', a='a#card-1-a', b='b#card-1-b', kind='same idea', title='Bridge title', text=W, whose='ours', why='PRIVATE', status='approved') | k]))
def run(lib, *a): r = subprocess.run([sys.executable, S / 'scripts/fwaat.py', *a], capture_output=True, text=True, env=os.environ | {'FWAAT_LIBRARY': str(lib)}); return r.returncode, r.stdout + r.stderr
def swap(f, a, b): t = f.read_text(); assert a in t; f.write_text(t.replace(a, b, 1))
def test_good_paper_passes(lib): assert run(lib, 'words', 'a')[0] == 0 and run(lib, 'links')[0] == 0
def test_long_card_is_refused(lib): swap(lib / 'a/words.md', W, 'word ' * 51); c, o = run(lib, 'words', 'a'); assert c and '51 words' in o
def test_reserved_name_is_refused(lib): swap(lib / 'a/words.md', '## Card 0 a', '## Zoom'); c, o = run(lib, 'words', 'a'); assert c and 'uses this name' in o
def test_answer_may_run_over_lines(lib):
    swap(lib / 'a/words.md', W, 'Ask?\nSlips: One | Two\nIf: You said one.\nIf: You said two.\nThen: First line\nsecond line.\n'); run(lib, 'build', 'a'); assert 'First line second line.' in (lib / 'a/a.html').read_text()
def test_link_to_nowhere_is_refused(lib): link(lib, b='b#nothing'); assert run(lib, 'links')[0]
def test_web_holds_only_approved_work(lib):
    out = lib / 'out'; assert run(lib, 'web', str(out))[0] == 0; all_ = lambda: ''.join(f.read_text() for f in out.rglob('*.html')); assert 'Bridge title' in all_() and 'PRIVATE' not in all_() and str(lib) not in all_()
    link(lib, status='proposed'); run(lib, 'web', str(out)); assert 'Bridge title' not in all_()
    swap(lib / 'b/words.md', 'Status: approved', 'Status: draft'); run(lib, 'web', str(out)); assert not (out / 'b').exists() and (out / 'a').exists()
def test_web_never_overwrites_a_strange_folder(lib): d = lib / 'mine'; d.mkdir(); (d / 'x').write_text('keep'); assert run(lib, 'web', str(d))[0] and (d / 'x').read_text() == 'keep'
def test_rename_changes_every_file(lib): run(lib, 'rename', 'a', 'Card 1 a', 'New name'); assert run(lib, 'words', 'a')[0] == 0 and run(lib, 'links')[0] == 0 and 'a#new-name' in (lib / 'links.json').read_text()
def test_skill_link_shows_when_set(lib): (lib / 'library.json').write_text('{"site": "https://example.org/x", "skill": "https://example.org/skill"}'); out = lib / 'out'; run(lib, 'web', str(out)); assert all('https://example.org/skill' in (out / p / 'index.html').read_text() for p in ('.', 'a'))
def test_web_keeps_files_it_did_not_write(lib):
    out = lib / 'out'; assert run(lib, 'web', str(out))[0] == 0; (out / 'CNAME').write_text('x'); n = lib / 'out.new'; n.mkdir(); (n / 'thesis').write_text('x')
    assert run(lib, 'web', str(out))[0] and (out / 'CNAME').exists() and (n / 'thesis').exists(); (out / 'CNAME').unlink(); assert run(lib, 'web', str(out))[0] == 0 and (n / 'thesis').exists()
@pytest.mark.parametrize('a,b', [('Kind: paper', 'Kind: <img src=q onerror=x>'), ('Kind: paper', 'Kind: paper\nPage link: javascript:x')])
def test_header_cannot_carry_script(lib, a, b): swap(lib / 'a/words.md', a, b); assert run(lib, 'words', 'a')[0]
def test_page_word_is_escaped(lib): swap(lib / 'a/words.md', 'Kind: paper', 'Kind: paper\nPage word: <img src=q>'); run(lib, 'build', 'a'); assert '<img src=q>' not in (lib / 'a/a.html').read_text()
def test_drafts_are_marked(lib): swap(lib / 'b/words.md', 'Status: approved', 'Status: draft'); out = lib / 'out'; run(lib, 'web', str(out), '--all'); assert 'do not share' in (out / 'b/index.html').read_text() and 'do not share' not in (out / 'a/index.html').read_text()
def test_about_page_is_made_and_linked(lib):
    out = lib / 'out'; run(lib, 'web', str(out)); assert not (out / 'about').exists() and '../about/' not in (out / 'a/index.html').read_text() and 'The paper: Paper a' in (out / 'a/index.html').read_text()
    (lib / 'about.md').write_text('Title: What?\nLine: A line\n\n## One <b>\nText [here](a/).\n\n- [x](https://example.org/)\n- y\n'); assert run(lib, 'web', str(out))[0] == 0; t = (out / 'about/index.html').read_text()
    assert '<h2>One &lt;b&gt;</h2><p>Text <a href="../a/">here</a>.</p>' in t and t.count('<li>') == 2 and '../about/' in (out / 'a/index.html').read_text() and 'href="about/"' in (out / 'index.html').read_text()
def test_about_refuses_script_links(lib): (lib / 'about.md').write_text('Title: T\nLine: L\n\n[x](javascript:y)\n'); assert run(lib, 'web', str(lib / 'out'))[0]
