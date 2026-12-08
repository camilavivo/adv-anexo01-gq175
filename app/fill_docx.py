import re, unicodedata
from docx import Document
from docx.shared import Pt, RGBColor
from docx.enum.text import WD_ALIGN_PARAGRAPH


def _norm(s):
    s = unicodedata.normalize('NFKC', s or '').replace('\xa0', ' ')
    return re.sub(r'\s*/\s*', '/', re.sub(r'\s+', ' ', s).strip().lower()).replace('→','->')


def _map(pairs):
    out = {}
    for p in pairs:
        k = _norm(p['item'])
        if k in out: raise ValueError(f'Item duplicado: {k}')
        if not p['descricao'].strip(): raise ValueError(f'Descricao vazia: {k}')
        out[k] = p['descricao']
    return out


def _table(doc, count):
    matches = [t for t in doc.tables if len(t.rows)==count+1 and len(t.rows[0].cells)==3 and _norm(t.rows[0].cells[1].text)=='item obrigatório' and _norm(t.rows[0].cells[2].text)=='descrição prática']
    if len(matches)!=1: raise ValueError(f'Tabela oficial de {count} itens nao identificada inequivocamente')
    return matches[0]


def _format_cell(cell, text, label):
    cell.text = ''
    p = cell.paragraphs[0]
    p.clear()
    p.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
    # Preserve literal text; apply emphasis to fixed warning and explicit Markdown bold only.
    warning = r'Siga corretamente o modo de usar\. Não desaparecendo os sintomas, procure orientação de um profissional de saúde\.?'
    pattern = r'(\*\*[^*]+\*\*|' + warning + r')' if 'advertências' == _norm(label) else r'(\*\*[^*]+\*\*)'
    for part in re.split(pattern,text,flags=re.IGNORECASE):
        if not part: continue
        marked=part.startswith('**') and part.endswith('**')
        run=p.add_run(part[2:-2] if marked else part)
        run.font.name='Arial'; run.font.size=Pt(9); run.font.color.rgb=RGBColor(0,0,0)
        if marked or (_norm(label)=='advertências' and re.fullmatch(warning,part,re.IGNORECASE)): run.bold=True


def fill_docx(template_path,t3_pairs,t4_pairs):
    doc=Document(template_path)
    report={}
    for name,count,pairs in [('tabela3',22,t3_pairs),('tabela4',6,t4_pairs)]:
        t=_table(doc,count); data=_map(pairs)
        rows={_norm(r.cells[1].text):r for r in t.rows[1:]}
        if len(rows)!=count: raise ValueError(f'Rotulos duplicados no modelo: {name}')
        missing=set(rows)-set(data); unknown=set(data)-set(rows)
        if missing or unknown: raise ValueError(f'{name}: ausentes={sorted(missing)}; desconhecidos={sorted(unknown)}')
        report[name]={'preenchidos':[],'nao_encontrados':[]}
        for k,r in rows.items():
            label=r.cells[1].text.strip(); _format_cell(r.cells[2],data[k],label)
            report[name]['preenchidos'].append(label)
    return doc,report
