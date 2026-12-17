"""Actual document-location fixtures; no course content is accepted here."""
import os
import json
import base64
import io
import tempfile
import unittest
from pathlib import Path

from app.mooc_material_locations import ensure_location_catalog, render_pdf_location, LocatedHTML


class ActualMaterialLocationChecks(unittest.TestCase):
    def test_actual_pdf_table_cells_vector_region_crop_and_stale_source(self):
        import fitz
        from PIL import Image
        with tempfile.TemporaryDirectory(dir=os.environ['TMPDIR']) as folder:
            root=Path(folder);source=root/'material.pdf'
            with fitz.open() as document:
                page=document.new_page(width=400,height=400)
                page.insert_text((40,35),'Table 1: Observations')
                for x in [40,140,240]:page.draw_line((x,60),(x,160))
                for y in [60,110,160]:page.draw_line((40,y),(240,y))
                for x,y,text in [(50,85,'Input'),(150,85,'Output'),(50,135,'2'),(150,135,'5')]:
                    page.insert_text((x,y),text)
                page.draw_circle((120,260),45)
                page.insert_text((40,340),'Figure 1: Geometric object')
                document.save(source)
            catalog_path,catalog=ensure_location_catalog(source,'actual-fixture')
            page=catalog['pages'][0]
            self.assertTrue(any(item['kind']=='pdf_vector_region_candidate' for item in page['figures']))
            table=next(table for table in page['tables'] if table.get('rows')==[['Input','Output'],['2','5']])
            crop=render_pdf_location(catalog_path,table['id'],root/'actual-table.png')
            with Image.open(crop['image']) as image:self.assertEqual(image.size,(400,200))
            self.assertEqual(crop['readingStatus'],'actual_crop_available_not_yet_reviewed')
            with source.open('ab') as output:output.write(b'\n% actual fixture version change\n')
            with self.assertRaisesRegex(ValueError,'来源文件已改变'):
                render_pdf_location(catalog_path,table['id'],root/'stale.png')

    def test_actual_html_table_rows_and_figure_location_are_retained(self):
        parser=LocatedHTML()
        parser.feed('<img id="diagram" src="plot.svg" alt="Measured values">'
                    '<table id="results"><caption>Actual observations</caption>'
                    '<tr><th>x</th><th>y</th></tr><tr><td>2</td><td><b>5</b></td></tr></table>')
        self.assertEqual(parser.tables[0]['rows'],[['x','y'],['2','5']])
        self.assertEqual(parser.tables[0]['caption'],'Actual observations')
        self.assertEqual(parser.figures[0]['elementId'],'diagram')

    def test_inline_images_become_exact_files_and_shared_index_keeps_all_locations(self):
        from PIL import Image
        from app.mooc_material_locations import attach_location_catalog,source_unit_reference
        with tempfile.TemporaryDirectory(dir=os.environ['TMPDIR'])as folder:
            root=Path(folder);stream=io.BytesIO();Image.new('RGB',(3,2),(12,34,56)).save(stream,format='PNG')
            content=stream.getvalue();uri='data:image/png;base64,'+base64.b64encode(content).decode()
            source=root/'actual-source.html';source.write_text('<p>All original source words.</p>'
                +''.join(f'<img id="figure-{i}" src="{uri}" alt="Original caption {i}">'for i in range(3))
                +'<table><tr><td>Actual cell</td></tr></table>')
            original_path,original=ensure_location_catalog(source,'actual-inline-fixture')
            original_bytes=original_path.read_bytes();original_mtime=original_path.stat().st_mtime_ns
            units=[{'id':'unit-'+str(i),'sourceId':'actual-inline-fixture','path':str(source),
                'page':None,'text':'All original source words.'}for i in range(2)]
            attach_location_catalog(units,source,'actual-inline-fixture')
            self.assertEqual(original_path.read_bytes(),original_bytes)
            self.assertEqual(original_path.stat().st_mtime_ns,original_mtime)
            self.assertEqual(units[0]['locationCatalog'],units[1]['locationCatalog'])
            self.assertEqual(units[0]['figureCount'],3);self.assertEqual(units[0]['tableCount'],1)
            self.assertNotIn('figures',units[0]);self.assertNotIn('data:image/',json.dumps(units))
            catalog=json.loads(Path(units[0]['locationCatalog']).read_text())
            self.assertEqual(len(catalog['pages'][0]['figures']),3)
            self.assertEqual(catalog['pages'][0]['tables'],original['pages'][0]['tables'])
            for figure in catalog['pages'][0]['figures']:
                self.assertEqual(Path(figure['url']).read_bytes(),content)
                with Image.open(figure['url'])as image:self.assertEqual(image.size,(3,2))
            self.assertEqual(source_unit_reference(units[0])['text'],units[0]['text'])

    def test_legacy_embedded_unit_projects_full_text_without_mutating_its_original(self):
        from app.mooc_material_locations import source_unit_reference
        with tempfile.TemporaryDirectory(dir=os.environ['TMPDIR'])as folder:
            source=Path(folder)/'source.html';source.write_text('<p>Complete original text.</p><img src="plot.svg">')
            path,catalog=ensure_location_catalog(source,'legacy-fixture')
            unit={'id':'original-unit','sourceId':'legacy-fixture','page':None,'path':str(source),
                'text':'Complete original text.','locationCatalog':str(path),'figures':catalog['pages'][0]['figures']}
            projected=source_unit_reference(unit)
            self.assertEqual(projected['text'],unit['text']);self.assertEqual(projected['figureCount'],1)
            self.assertIn('figures',unit);self.assertNotIn('figures',projected)
            self.assertEqual(json.loads(Path(projected['locationCatalog']).read_text())['pages'][0]['figures'],unit['figures'])
