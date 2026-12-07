import sys,tempfile,unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from build_stroke_staging import prepare_public
class PublicBuild(unittest.TestCase):
 def test_private_records_refused(self):
  with tempfile.TemporaryDirectory() as path:
   p=Path(path);(p/'records-000.json').write_text('[]')
   with self.assertRaises(ValueError):prepare_public(p)
 def test_screening_redirects_to_authenticated_host(self):
  with tempfile.TemporaryDirectory() as path:
   p=Path(path);(p/'index.html').write_text('<a href="/dysphagia/screening/">screen</a> STAGING · Stroke KB')
   prepare_public(p)
   self.assertIn('https://review.dysphagia-kb.app/',(p/'index.html').read_text())
   self.assertNotIn('STAGING',(p/'index.html').read_text())
 def test_root_dysphagia_shell_keeps_hash_links_and_resolves_assets(self):
  with tempfile.TemporaryDirectory() as path:
   p=Path(path);(p/'dysphagia').mkdir()
   (p/'dysphagia/index.html').write_text('<head></head><link href="styles.css"><script src="app.js"></script><a href="#/search/">Searches</a>')
   (p/'chapter-bar.js').write_text("const chapter=location.pathname.startsWith('/aphasia/')?'aphasia':null;")
   prepare_public(p)
   text=(p/'dysphagia-home.html').read_text()
   self.assertIn('href="/dysphagia/styles.css"',text)
   self.assertIn('src="/dysphagia/app.js"',text)
   self.assertIn('href="#/search/"',text)
   self.assertIn('window.STROKE_ROOT_CHAPTER="dysphagia"',text)
   self.assertNotIn('location.replace',(p/'chapter-bar.js').read_text())
