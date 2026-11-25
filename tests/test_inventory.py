import json, subprocess, sys, tempfile, unittest
from pathlib import Path
from zipfile import ZipFile
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from scripts.audit_inventory import inspect_workbook, inventory, digest, xml
N='http://schemas.openxmlformats.org/spreadsheetml/2006/main'
R='http://schemas.openxmlformats.org/officeDocument/2006/relationships'

def fixture(p):
    def cell(ref,text):return f'<c r="{ref}" t="inlineStr"><is><t>{text}</t></is></c>'
    with ZipFile(p,'w') as z:
        z.writestr('xl/workbook.xml',f'<workbook xmlns="{N}" xmlns:r="{R}"><sheets><sheet name="آجال الصفقات" sheetId="1" r:id="r1"/></sheets></workbook>')
        z.writestr('xl/_rels/workbook.xml.rels','<Relationships><Relationship Id="r1" Target="worksheets/sheet1.xml"/><Relationship Id="ext" TargetMode="External" Target="https://invalid.example/" Type="link"/></Relationships>')
        z.writestr('xl/worksheets/sheet1.xml',f'<worksheet xmlns="{N}"><dimension ref="B6:AJ12"/><sheetData><row r="6">{cell("B6","Group")}</row><row r="7">{cell("D7","Subject")}</row><row r="8"><c r="B8"><v>1</v></c>{cell("D8","Synthetic tender")}{cell("F8","synthetic")}{cell("AJ8","12,5")}<c r="R8"><f>Q8+15</f><v>123</v></c></row><row r="9">{cell("C9","Lot 1")}<c r="R9" t="e"><f t="shared" si="0"/><v>#NUM!</v></c></row><row r="10" hidden="1"><c r="B10"><f>B8+1</f><v>2</v></c>{cell("D10","Synthetic tender 2")}{cell("AJ10","unknown")}</row><row r="12">{cell("D12","Unclassified")}</row></sheetData><mergeCells><mergeCell ref="B8:B9"/></mergeCells><conditionalFormatting sqref="R8:R9"><cfRule type="expression"/></conditionalFormatting></worksheet>')

class InventoryTests(unittest.TestCase):
    def setUp(self):self.tmp=tempfile.TemporaryDirectory();self.root=Path(self.tmp.name);self.p=self.root/'fixture.xlsx';fixture(self.p)
    def tearDown(self):self.tmp.cleanup()
    def sheet(self):return inspect_workbook(self.p)['sheets'][0]
    def test_source_immutable(self):
        before=digest(self.p);self.sheet();self.assertEqual(before,digest(self.p))
    def test_merge_relationship(self):
        p=self.sheet()['procurement_candidates'];self.assertEqual(p['numbered_rows'],[8,10]);self.assertEqual(p['continuation_rows'],[{'row':9,'parent_row':8}]);self.assertEqual(p['other_unclassified_rows'],[12]);self.assertEqual(p['total_candidate_rows'],3)
    def test_formula_and_cache(self):
        s=self.sheet();self.assertEqual(s['formula_count'],3);self.assertEqual(s['cached_errors'],[{'cell':'R9','error':'#NUM!'}]);self.assertEqual(s['formulas'][1]['attributes']['t'],'shared')
    def test_structural(self):
        s=self.sheet();self.assertEqual(s['hidden_rows'],['10']);self.assertEqual(s['conditional_formats'][0]['range'],'R8:R9');self.assertEqual(s['headers'][1]['cell'],'D7')
    def test_external_not_resolved(self):self.assertEqual(len(inspect_workbook(self.p)['external_relationships']),1)
    def test_amount_unknown(self):
        a=self.sheet()['procurement_candidates']['amount_candidates'];self.assertEqual(a['nonnumeric_status_or_other'],['AJ10']);self.assertEqual(a['missing'],['AJ9'])
    def test_duplicates(self):
        (self.root/'copy.xlsx').write_bytes(self.p.read_bytes());r=inventory(self.root,self.root/'out'/'audit.json');self.assertEqual(r['unique_files'],1);self.assertEqual(len(r['workbooks']),1);self.assertTrue((self.root/'out'/'audit.json').exists())
    def test_reject_dtd(self):
        p=self.root/'bad.xlsx'
        with ZipFile(p,'w') as z:z.writestr('bad.xml','<!DOCTYPE x [<!ENTITY e "unsafe">]><x>&e;</x>')
        with ZipFile(p) as z,self.assertRaises(ValueError):xml(z,'bad.xml')
    def test_git_ignored(self):
        root=Path(__file__).resolve().parents[1]
        if not (root/'.git').exists():self.skipTest('not a Git working tree')
        for path in ('raw/restricted/example.xlsx','reports/inventory.json','processed/private.json','validated/private.json','evaluation/local/private.json','manifests/private.json','.env'):
            self.assertEqual(subprocess.run(['git','check-ignore','-q',path],cwd=root).returncode,0,path)
    def test_traceability_counts(self):
        import re
        text=(Path(__file__).resolve().parents[1]/'docs/REQUIREMENTS_TRACEABILITY.md').read_text(encoding='utf-8')
        for prefix,count in [('BF',18),('LC',9),('UC',14)]:self.assertEqual(set(re.findall(r'^\| '+prefix+r'(\d\d) \|',text,re.M)),{f'{i:02d}' for i in range(1,count+1)})

if __name__=='__main__':unittest.main()
