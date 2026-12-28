"""Render the six public app documents. No other repository content is published."""
from html import escape
from pathlib import Path
import re
import shutil

site = Path('_site')
site.mkdir()
shutil.copyfile('flashtool/hififlash/gui/assets/logo.svg', site / 'logo.svg')
labels = {'de': ['Datenschutz', 'Daten löschen', 'Support'],
          'en': ['Privacy', 'Delete data', 'Support']}
slugs = ['privacy', 'delete-data', 'support']
mail = 'olm@cativa.net'
policy = 'https://docs.github.com/en/site-policy/privacy-policies/github-general-privacy-statement'
css = """
*{box-sizing:border-box}body{margin:auto;max-width:48rem;padding:1.4rem;background:#101826;
color:#edf4ff;font:1.08rem/1.65 system-ui,sans-serif;overflow-wrap:anywhere}
header,nav{display:flex;align-items:center;gap:1rem;flex-wrap:wrap}
header{font-weight:700}header a{margin-left:auto}nav{padding:1rem 0;border-bottom:1px solid #43536b}
a{color:#61dbed;text-underline-offset:.25em}a[aria-current]{color:white;font-weight:700}
h1,h2{line-height:1.2;margin:1.6em 0 .6em}h1{font-size:clamp(1.6rem,6vw,2.4rem)}
h2{font-size:1.35rem;color:#91e7cd}p{color:#ced9ed}footer{margin:3rem 0 1rem}
"""

def render(block):
    tag = 'h1' if block.startswith('# ') else 'h2' if block.startswith('## ') else 'p'
    body = escape(block.lstrip('# '))
    body = body.replace(mail, f'<a href="mailto:{mail}">{mail}</a>')
    body = body.replace(policy, f'<a href="{policy}">GitHub Privacy Statement</a>')
    return f'<{tag}>{body}</{tag}>'


for lang, other in [('de', 'en'), ('en', 'de')]:
    prefix = 'en/' if lang == 'en' else ''
    alternate = '' if prefix else 'en/'
    language = 'Deutsch' if prefix else 'English'
    for slug in ['', *slugs]:
        doc = slug or 'privacy'
        source = Path(f'app/legal/{lang}/{doc}.md').read_text(encoding='utf-8')
        assert source.startswith('# ') and mail in source and 'Hi-Fi Bridge' in source
        title = escape(source.splitlines()[0][2:])
        content = '\n'.join(map(render, source.strip().split('\n\n')))
        root = '../' * (int(bool(slug)) + int(bool(prefix))) or './'
        nav = ''
        for key, label in zip(slugs, labels[lang]):
            current = ' aria-current="page"' if key == doc else ''
            nav += f'<a href="{root}{prefix}{key}/"{current}>{label}</a>'
        target = site / prefix / slug
        target.mkdir(parents=True, exist_ok=True)
        (target / 'index.html').write_text(f"""<!doctype html>
<html lang="{lang}"><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{title} · Hi-Fi Bridge</title><style>{css}</style>
<header><img width="42" height="42" alt="" src="{root}logo.svg">Hi-Fi Bridge
<a lang="{other}" hreflang="{other}" href="{root}{alternate}{doc}/">{language}</a></header>
<nav>{nav}</nav><main>{content}</main>
<footer><a href="https://github.com/iskaron/hifi-bridge">Hi-Fi Bridge · GitHub</a></footer>
</html>""", encoding='utf-8')

for page in site.rglob('*.html'):
    for link in re.findall(r'(?:src|href)="([^"]+)"', page.read_text(encoding='utf-8')):
        if not link.startswith(('mailto:', 'https://')):
            dest = (page.parent / link).resolve()
            assert dest.is_relative_to(site.resolve())
            assert (dest / 'index.html' if link.endswith('/') else dest).is_file(), link
