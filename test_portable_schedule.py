"""Portable LaunchAgent configuration tests (do not modify a real Mac schedule)."""
import plistlib
import tempfile
import unittest
from pathlib import Path
from portable_scheduler import build_plist,LABEL,HOURS

class PortableScheduleTests(unittest.TestCase):
    def test_bundled_application_schedule_is_three_daily_jobs(self):
        with tempfile.TemporaryDirectory() as temp:
            app=Path(temp)/"Dealer Atlas Professional.app"/"Contents"/"MacOS"/"Dealer Atlas Professional"
            app.parent.mkdir(parents=True)
            app.write_text("synthetic executable")
            record=build_plist(app,Path(temp)/"Data",True)
            self.assertEqual(record["Label"],LABEL)
            self.assertEqual([x["Hour"] for x in record["StartCalendarInterval"]],list(HOURS))
            self.assertEqual(record["ProgramArguments"][1:3],
                             ["--worker","inventory_service"])
            self.assertFalse(record["RunAtLoad"])
            self.assertTrue(plistlib.loads(plistlib.dumps(record)))
    def test_source_schedule_uses_existing_service(self):
        with tempfile.TemporaryDirectory() as temp:
            exe=Path(temp)/"python"
            script=Path(temp)/"inventory_service.py"
            exe.write_text("")
            script.write_text("")
            record=build_plist(exe,temp,False,script)
            self.assertIn("inventory_service.py",record["ProgramArguments"][1])
            self.assertEqual(record["EnvironmentVariables"]["DEALER_ATLAS_DATA_DIR"],
                             str(Path(temp).resolve()))
    def test_non_app_cannot_impersonate_bundled_schedule(self):
        with tempfile.TemporaryDirectory() as temp:
            exe=Path(temp)/"fake"
            exe.write_text("")
            with self.assertRaises(ValueError):
                build_plist(exe,temp,True)

if __name__=="__main__":
    unittest.main()
