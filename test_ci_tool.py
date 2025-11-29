import unittest
import json
import os
from ci_tool import BazelParser, GitLabParser, Reporter, Status, JobResult

class TestUnifiedTool(unittest.TestCase):
    def test_bazel_parsing(self):
        # Create dummy BEP file
        data = {
            "events": [
                {"targetCompleted": {"label": "//foo:bar", "success": True}},
                {"targetCompleted": {"label": "//foo:baz", "success": False, "failureDetail": {"message": "failed to build"}}},
                {"targetCompleted": {"label": "//foo:qux", "success": False}}
            ]
        }
        with open("test_bep.json", "w") as f:
            json.dump(data, f)
            
        parser = BazelParser()
        results = parser.parse("test_bep.json")
        
        self.assertEqual(len(results), 3)
        self.assertEqual(results[0].status, Status.PASSED)
        self.assertEqual(results[1].status, Status.FAILED_TO_BUILD)
        self.assertEqual(results[2].status, Status.FAILED)
        
        os.remove("test_bep.json")

    def test_reporter(self):
        results = [
            JobResult(name="job1", status=Status.PASSED, stage="test"),
            JobResult(name="job2", status=Status.FAILED, details="error", stage="build")
        ]
        
        html = Reporter.generate_html(results)
        self.assertIn("job1", html)
        self.assertIn("job2", html)
        self.assertIn("PASSED", html)
        
        md = Reporter.generate_markdown(results)
        self.assertIn("✅ PASSED", md)
        self.assertIn("❌ FAILED", md)

if __name__ == '__main__':
    unittest.main()
