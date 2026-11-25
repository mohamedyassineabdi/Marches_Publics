"""Offline inventory, never evaluate workbook formulae or resolve external links.
Run from repository root; all detailed outputs are restricted to reports/.
"""
import argparse
from collections import Counter, defaultdict
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path, PurePosixPath
import posixpath
import re
import xml.etree.ElementTree as ET
from zipfile import ZipFile

NS={'s':'http://schemas.openxmlformats.org/spreadsheetml/2006/main'}
REL='{http://schemas.openxmlformats.org/officeDocument/2006/relationships}'
MAX_XML=32*1024*1024
MAX_UNCOMPRESSED=150*1024*1024

def digest(path):
    h=hashlib.sha256()
    with path.open('rb') as f:
        for block in iter(lambda:f.read(1024*1024),b''): h.update(block)
    return h.hexdigest()

def xml(z, name):
    info=z.getinfo(name)
    if info.file_size>MAX_XML: raise ValueError('XML entry too large')
    data=z.read(info)
    if re.search(br'<!\s*(DOCTYPE|ENTITY)',data,re.I): raise ValueError('DTD/entity prohibited')
    return ET.fromstring(data)

def column(ref): return re.match(r'[A-Z]+',ref).group()

def value(c, strings):
    if c is None: return None
    v=c.findtext('s:v',None,NS)
    if c.get('t')=='s' and v is not None:return strings[int(v)]
    if c.get('t')=='inlineStr':return ''.join(t.text or '' for t in c.findall('.//s:t',NS))
    return v

def has_value(c, strings):
    v=value(c,strings)
    return v is not None and bool(v.strip())

def style_format(c, xfs, formats):
    if c is None:return None
    idx=int(c.get('s','0'))
    num=int(xfs[idx].get('numFmtId','0')) if idx<len(xfs) else 0
    return {'id':num,'custom':formats.get(num)}

def classify_amounts(rows, selected, strings):
    # Recognize decimal strings without choosing an interpretation of ambiguous thousands separators.
    groups=defaultdict(list)
    for i in selected:
        c=rows[i].get('AJ');v=value(c,strings)
        if v is None or not v.strip():kind='missing'
        elif re.fullmatch(r'[+-]?\d+(?:[.,]\d+)?',v.strip()):kind='plain_numeric_candidate'
        elif re.fullmatch(r'[+-]?\d[\d \u00a0\u202f.,]*',v.strip()):kind='formatted_or_ambiguous_candidate'
        else:kind='nonnumeric_status_or_other'
        groups[kind].append(f'AJ{i}')
    return dict(groups)

def inspect_workbook(path):
    with ZipFile(path) as z:
        names=z.namelist()
        if len(names)!=len(set(names)) or sum(i.file_size for i in z.infolist())>MAX_UNCOMPRESSED:raise ValueError('Unsafe archive size or duplicate entries')
        if any(PurePosixPath(n).is_absolute() or '..' in PurePosixPath(n).parts or '\\' in n for n in names):raise ValueError('Unsafe archive path')
        strings=[''.join(t.text or '' for t in si.findall('.//s:t',NS)) for si in xml(z,'xl/sharedStrings.xml')] if 'xl/sharedStrings.xml' in names else []
        wb=xml(z,'xl/workbook.xml')
        rels={r.get('Id'):r for r in xml(z,'xl/_rels/workbook.xml.rels')}
        styles=xml(z,'xl/styles.xml') if 'xl/styles.xml' in names else ET.Element('styles')
        xf_node=styles.find('s:cellXfs',NS)
        xfs=list(xf_node) if xf_node is not None else []
        formats={int(f.get('numFmtId')):f.get('formatCode') for f in styles.findall('s:numFmts/s:numFmt',NS)}
        external=[]
        for name in names:
            if name.endswith('.rels'):
                external.extend({'part':name,'relationship_id':r.get('Id'),'type':r.get('Type','').rsplit('/',1)[-1]} for r in xml(z,name) if r.get('TargetMode')=='External')
        result={'file':path.name,'sha256':digest(path),'bytes':path.stat().st_size,'external_relationships':external,'macro_parts':[n for n in names if 'vbaProject' in n],'date1904':(wb.find('s:workbookPr',NS).get('date1904','0') in ('1','true')) if wb.find('s:workbookPr',NS) is not None else False,'calculation_properties':dict(wb.find('s:calcPr',NS).attrib) if wb.find('s:calcPr',NS) is not None else {},'sheets':[]}
        for sheet in wb.findall('s:sheets/s:sheet',NS):
            rel=rels[sheet.get(REL+'id')]
            if rel.get('TargetMode')=='External':raise ValueError('External sheet prohibited')
            target=rel.get('Target'); part=posixpath.normpath(target.lstrip('/') if target.startswith('/') else posixpath.join('xl',target))
            if not part.startswith('xl/worksheets/'):raise ValueError('Unexpected worksheet path')
            root=xml(z,part); cells=root.findall('.//s:sheetData/s:row/s:c',NS); rows=defaultdict(dict)
            for c in cells:rows[int(re.search(r'\d+$',c.get('r')).group())][column(c.get('r'))]=c
            merges=[m.get('ref') for m in root.findall('s:mergeCells/s:mergeCell',NS)]
            formulas=[{'cell':c.get('r'),'expression':c.find('s:f',NS).text,'attributes':dict(c.find('s:f',NS).attrib),'cached_type':c.get('t','n'),'has_cache':c.findtext('s:v',None,NS) is not None} for c in cells if c.find('s:f',NS) is not None]
            errors=[{'cell':c.get('r'),'error':value(c,strings)} for c in cells if c.get('t')=='e']
            dim=root.find('s:dimension',NS)
            info={'name':sheet.get('name'),'state':sheet.get('state','visible'),'dimension':dim.get('ref') if dim is not None else None,'stored_cells':len(cells),'populated_cells':sum(has_value(c,strings) for c in cells),'merged_ranges':merges,'hidden_rows':[r.get('r') for r in root.findall('s:sheetData/s:row',NS) if r.get('hidden') in ('1','true')],'hidden_column_ranges':[dict(c.attrib) for c in root.findall('s:cols/s:col',NS) if c.get('hidden') in ('1','true')],'conditional_formats':[{'range':c.get('sqref'),'rule_types':[r.get('type') for r in c.findall('s:cfRule',NS)]} for c in root.findall('s:conditionalFormatting',NS)],'formula_count':len(formulas),'formulas':formulas,'formula_missing_cache_count':sum(not f['has_cache'] for f in formulas),'cached_errors':errors,'headers':[]}
            if sheet.get('name')=='آجال الصفقات':
                for i in (6,7):
                    for col,c in rows[i].items():
                        if has_value(c,strings) and c.find('s:f',NS) is None:info['headers'].append({'cell':c.get('r'),'label':value(c,strings)})
                # Only the known template's numbered rows and B-column merged spans are counted as candidates.
                # Cached formula numbering is evidence of workbook layout, not a verified procurement identifier.
                parents=[i for i,cs in sorted(rows.items()) if i>=8 and re.fullmatch(r'[1-9]\d*',value(cs.get('B'),strings) or '') and has_value(cs.get('D'),strings)]
                children={}
                for merge in merges:
                    m=re.fullmatch(r'B(\d+):B(\d+)',merge)
                    if m and int(m[1]) in parents:
                        for i in range(int(m[1])+1,int(m[2])+1):
                            if i not in parents:children[i]=int(m[1])
                selected=sorted(set(parents)|set(children)); data_cols=['C','D','F','G','L','N','O','Q','S','AB','AF','AH','AI','AJ','AK','AL']
                repeated=defaultdict(list); row_sigs=defaultdict(list)
                for i in parents:
                    ref=value(rows[i].get('C'),strings)
                    if ref and ref.strip():repeated[' '.join(ref.split()).casefold()].append(f'C{i}')
                for i in selected:
                    sig=tuple(value(rows[i].get(k),strings) for k in data_cols)
                    if any(v is not None and v.strip() for v in sig):row_sigs[sig].append(i)
                profiles={}
                for col in data_cols:
                    present=[rows[i][col] for i in selected if has_value(rows[i].get(col),strings)]
                    profiles[col]={'populated':len(present),'missing':len(selected)-len(present),'cell_types':dict(Counter(c.get('t','n') for c in present)),'number_formats':[{'format':json.loads(k),'count':v} for k,v in Counter(json.dumps(style_format(c,xfs,formats),sort_keys=True) for c in present).items()]}
                other=[i for i,cs in rows.items() if i>=8 and i not in selected and any(has_value(cs.get(c),strings) and cs[c].find('s:f',NS) is None for c in ('C','D','F','AJ'))]
                info['procurement_candidates']={'numbered_rows':parents,'continuation_rows':[{'row':i,'parent_row':p} for i,p in sorted(children.items())],'total_candidate_rows':len(selected),'missing_parent_reference_cells':[f'C{i}' for i in parents if not has_value(rows[i].get('C'),strings)],'repeated_parent_reference_groups':[v for v in repeated.values() if len(v)>1],'exact_selected_field_duplicate_row_groups':[v for v in row_sigs.values() if len(v)>1],'other_unclassified_rows':other,'procedure_counts':dict(Counter(value(rows[i].get('F'),strings) or '(missing)' for i in parents)),'column_profiles':profiles,'amount_candidates':classify_amounts(rows,selected,strings),'deadline_formula_columns':{col:sum(column(f['cell'])==col for f in formulas) for col in ('M','P','R','T','V','W','X','Y','Z')},'volatile_today_formula_masters':sum(bool(re.search(r'\bTODAY\s*\(',f['expression'] or '',re.I)) for f in formulas)}
            result['sheets'].append(info)
    return result

def inventory(source, report):
    entries=[]; workbook_reports=[]; seen=set()
    for p in sorted(source.iterdir()):
        if p.is_symlink() or not p.is_file():continue
        h=digest(p); entries.append({'name':p.name,'sha256':h,'bytes':p.stat().st_size,'duplicate':h in seen,'classification':'restricted'})
        if p.suffix.lower()=='.xlsx' and h not in seen:workbook_reports.append(inspect_workbook(p))
        seen.add(h)
    if not entries:raise ValueError('No source files found')
    if not workbook_reports:raise ValueError('No workbook found')
    output={'generated_at':datetime.now(timezone.utc).isoformat(),'source_files':entries,'unique_files':len(seen),'workbooks':workbook_reports,'validation':'inventory_only_not_legal_validation'}
    report.parent.mkdir(parents=True,exist_ok=True)
    import os,tempfile
    fd,tmp=tempfile.mkstemp(dir=report.parent,prefix='.inventory-')
    try:
        with os.fdopen(fd,'w',encoding='utf-8') as f:json.dump(output,f,ensure_ascii=False,indent=2)
        os.replace(tmp,report)
    finally:
        if os.path.exists(tmp):os.unlink(tmp)
    return output

def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--source',type=Path,default=Path('raw/restricted'));parser.add_argument('--report',type=Path,default=Path('reports/inventory.json'));args=parser.parse_args()
    # Refuse to generate detailed outputs outside the ignored local reports directory.
    allowed=Path('reports').resolve()
    if not args.report.resolve().is_relative_to(allowed):parser.error('report must remain under reports/')
    data=inventory(args.source,args.report)
    print(json.dumps({'files':len(data['source_files']),'unique_files':data['unique_files'],'workbooks':len(data['workbooks']),'sheets':sum(len(w['sheets']) for w in data['workbooks']),'formula_cells':sum(s['formula_count'] for w in data['workbooks'] for s in w['sheets']),'cached_errors':sum(len(s['cached_errors']) for w in data['workbooks'] for s in w['sheets'])}))
if __name__=='__main__':main()
