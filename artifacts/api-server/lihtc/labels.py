"""Refresh the four display-only inputs without deleting Excel formula caches."""
from xml.dom.minidom import parseString
from zipfile import ZipFile
from openpyxl import load_workbook


def relabel(source, out, deal):
    wb = load_workbook(source, data_only=True)

    def location(key):
        sheet, addr = next(wb.defined_names[key].destinations)
        return sheet, addr.replace('$', '')

    def value(key):
        sheet, cell = location(key)
        return wb[sheet][cell].value or ''

    fields = {k: deal.get(k.lower(), 'Deal' if k == 'DEAL_NAME' else '')
              for k in ('DEAL_NAME', 'SPONSOR', 'ANALYST', 'ADDRESS')}
    changes = {}
    for key, text in fields.items():
        sheet, addr = location(key)
        if sheet != '02_Inputs':
            raise RuntimeError('Unknown workbook layout')
        changes[addr] = text
    name, sponsor, analyst = fields['DEAL_NAME'], fields['SPONSOR'], fields['ANALYST']
    subtitle = (f"Sponsor: {sponsor} · {value('DEAL_STATE')} · {value('DEAL_TYPE')} · "
                f"{value('TOTAL_UNITS')} units ({value('LIHTC_UNITS')} LIHTC) · PIS {value('PIS_YEAR')}"
                f" · vintage {value('VINTAGE_LABEL')} · analyst {analyst}")
    edits = {'xl/worksheets/sheet2.xml': changes,
             'xl/worksheets/sheet1.xml': {'A1': name + ' — LIHTC Underwriting Model', 'A2': subtitle},
             'xl/worksheets/sheet18.xml': {'C14': analyst, 'C15': name + ' — ' + sponsor}}
    with ZipFile(source) as original, ZipFile(out, 'w') as dest:
        for entry in original.infolist():
            data = original.read(entry)
            if entry.filename in edits:
                doc = parseString(data)
                cells = {c.getAttribute('r'): c for c in doc.getElementsByTagName('c')}
                for addr, text in edits.pop(entry.filename).items():
                    cell = cells.get(addr)
                    if cell is None or bool(cell.getElementsByTagName('f')) == (entry.filename == 'xl/worksheets/sheet2.xml'):
                        raise RuntimeError('Unexpected label cell')
                    for child in list(cell.childNodes):
                        if child.nodeName != 'f':
                            cell.removeChild(child)
                    if cell.getElementsByTagName('f'):
                        cell.setAttribute('t', 'str')
                        node = cell.appendChild(doc.createElement('v'))
                    else:
                        cell.setAttribute('t', 'inlineStr')
                        node = cell.appendChild(doc.createElement('is')).appendChild(doc.createElement('t'))
                        node.setAttribute('xml:space', 'preserve')
                    node.appendChild(doc.createTextNode(text))
                data = doc.toxml(encoding='UTF-8')
                doc.unlink()
            dest.writestr(entry, data)
    if edits:
        raise RuntimeError('Missing label worksheet')
