"""Build the printable guide from the same chapters as the online edition."""
import json
from html import escape
from pathlib import Path
from subprocess import run, check_output
from tempfile import TemporaryDirectory

root = Path(__file__).resolve().parents[1]
chapters = json.loads((root/'src/pages/guide.json').read_text())
html = '''<html><head><meta charset="utf-8"><title>ACQ/4.0 LIHTC User Guide</title><style>
@page {size: 8.5in 11in; margin: 0.75in;}
body {font-family: Liberation Sans; color: #25221d;}
p {font-size:11pt; line-height:122%; margin: 0 0 8pt;}
h1 {font-size:26pt;margin:20pt 0 6pt;}
h2 {font-size:13pt;margin:10pt 0 3pt;}
</style></head><body><p style="color:#855b1d"><b>ACQ/4.0  &nbsp; / &nbsp; LIHTC ACQUISITIONS</b></p>
<h1>User Guide</h1><p>From your first demo to investment committee approval</p><hr><h2>Contents</h2>'''
for i,(key,title,_,_) in enumerate(chapters,1):
    html += f'<p><b>{i:02}</b> &nbsp; <a style="color:#25221d" href="#{key}">{escape(title)}</a></p>'
html += '<hr><p>For training, start with chapter 2. Use fictional data in Demo Mode. For a specific question, search this PDF or use the in-app User Guide.</p><p>Practitioner reference only. Not legal, tax or investment advice.</p>'
for i,(key,title,summary,steps) in enumerate(chapters,1):
    html += f'<p style="page-break-before:always;color:#855b1d"><a name="{key}"></a><b>ACQ/4.0 &nbsp; / &nbsp; LIHTC USER GUIDE &nbsp; / &nbsp; CHAPTER {i:02}</b></p><h1>{escape(title)}</h1><p>{escape(summary)}</p><hr>'
    for heading,text in steps:
        html += f'<h2>{escape(heading)}</h2><p>{escape(text)}</p>'
with TemporaryDirectory() as d:
    source = Path(d)/'LIHTC-User-Guide.html'
    source.write_text(html+'</body></html>')
    run(['libreoffice',f'-env:UserInstallation={Path(d).as_uri()}/profile','--headless','--convert-to','pdf:writer_pdf_Export','--outdir',d,source],check=True)
    pdf = source.with_suffix('.pdf')
    pages = check_output(['pdftotext',pdf,'-']).decode().strip().split('\f')
    assert len(pages)==len(chapters)+1, len(pages)
    for page,(_,title,_,steps) in zip(pages[1:],chapters):
        assert title in page and all(h in ' '.join(page.split()) for h,_ in steps),title
    (root/'public'/pdf.name).write_bytes(pdf.read_bytes())
