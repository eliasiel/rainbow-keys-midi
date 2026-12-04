"""Offline contract checks for firmware imports and the PowerShell upload map."""
import ast
from pathlib import Path
import re
import unittest

ROOT = Path(__file__).resolve().parents[1]


@unittest.skipUnless((ROOT / "upload_to_pico.ps1").is_file(),
                     "Local-only upload_to_pico.ps1 is not included in source clones")
class DeploymentManifestTests(unittest.TestCase):
    def test_band_upload_names_match_runtime(self):
        tree = ast.parse((ROOT / "src/toy_band.py").read_text())
        constants = {
            node.targets[0].id: ast.literal_eval(node.value)
            for node in tree.body if isinstance(node, ast.Assign)
            and isinstance(node.targets[0], ast.Name)
            and node.targets[0].id in ("SONGS", "SONGS_ROOT")
        }
        script = (ROOT / "upload_to_pico.ps1").read_text()
        pairs = re.findall(r'@\{ Local = "([^"]+)"; Remote = "([^"]+)" \}', script)
        self.assertEqual([remote[:-4] for _, remote in pairs],
                         [name for _, name in constants["SONGS"]])
        self.assertEqual(constants["SONGS_ROOT"], "/band_songs")
        self.assertIn('-RemotePath "band_songs/$($s.Remote)"', script)

    def test_required_runtime_modules_are_uploaded(self):
        script = (ROOT / "upload_to_pico.ps1").read_text()
        block = re.search(r'\$Files = @\((.*?)\n\)', script, re.S).group(1)
        uploaded = set(re.findall(r'"([^"]+\.py)"', block))
        self.assertTrue({"toy_volume.py", "toy_song_art.py", "vs1053_patch.py"} <= uploaded)
        self.assertEqual(script.count('"vs1053_patch.py"'), 1)


if __name__ == "__main__":
    unittest.main()
