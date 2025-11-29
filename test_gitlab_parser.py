import unittest
from unittest.mock import MagicMock, patch
from gitlab_parser import GitLabJobParser, HTMLReportGenerator, generate_markdown_summary, GitLabJob

class TestGitLabParser(unittest.TestCase):
    def setUp(self):
        self.parser = GitLabJobParser()
        self.jobs_data = [
            {"name": "job1", "stage": {"name": "test"}, "status": "SUCCESS", "webUrl": "http://gitlab/job1", "duration": 10},
            {"name": "job2", "stage": {"name": "build"}, "status": "FAILED", "failureReason": "SCRIPT_FAILURE", "webUrl": "http://gitlab/job2", "duration": 20},
            {"name": "job3", "stage": {"name": "deploy"}, "status": "FAILED", "failureReason": "JOB_EXECUTION_TIMEOUT", "webUrl": "http://gitlab/job3", "duration": 30},
            {"name": "job4", "stage": {"name": "test"}, "status": "SKIPPED", "webUrl": "http://gitlab/job4"},
            {"name": "job5", "stage": {"name": "build"}, "status": "FAILED", "failureReason": "RUNNER_SYSTEM_FAILURE", "webUrl": "http://gitlab/job5"},
        ]

    def test_parsing(self):
        self.parser.parse_jobs(self.jobs_data)
        
        self.assertEqual(len(self.parser.passed), 1)
        self.assertEqual(self.parser.passed[0].name, "job1")
        
        self.assertEqual(len(self.parser.failed_to_build), 2) # job2 (SCRIPT_FAILURE) and job5 (RUNNER_SYSTEM_FAILURE)
        self.assertEqual(self.parser.failed_to_build[0].name, "job2")
        
        self.assertEqual(len(self.parser.timeout), 1)
        self.assertEqual(self.parser.timeout[0].name, "job3")
        
        self.assertEqual(len(self.parser.skipped), 1)
        self.assertEqual(self.parser.skipped[0].name, "job4")

    def test_html_generation(self):
        self.parser.parse_jobs(self.jobs_data)
        generator = HTMLReportGenerator()
        html = generator.generate_report(self.parser)
        
        self.assertIn("Pipeline Execution Report", html)
        self.assertIn("job1", html)
        self.assertIn("job2", html)
        self.assertIn("failed", html) # CSS class
        self.assertIn("timeout", html) # CSS class

    def test_markdown_summary(self):
        self.parser.parse_jobs(self.jobs_data)
        md = generate_markdown_summary(self.parser)
        
        self.assertIn("### Pipeline Status Report", md)
        self.assertIn("✅ Passed Jobs", md)
        # self.assertIn("❌ Failed Jobs", md) # No generic failed jobs yet
        # Let's check my logic in gitlab_parser.py
        # failed_to_build is separate from failed.
        # job2 is SCRIPT_FAILURE -> failed_to_build
        # job3 is TIMEOUT -> timeout
        # job5 is RUNNER_SYSTEM_FAILURE -> failed_to_build
        # So 'failed' list should be empty in this case?
        # Let's check the code:
        # if failure_reason == ...: timeout
        # elif failure_reason == ...: failed_to_build
        # else: failed
        
        # So yes, with my test data, 'failed' list is empty.
        # Let's add a generic failed job
        self.jobs_data.append({"name": "job6", "stage": {"name": "test"}, "status": "FAILED", "failureReason": "UNKNOWN_REASON", "webUrl": "http://gitlab/job6"})
        
        # Re-parse
        self.parser = GitLabJobParser()
        self.parser.parse_jobs(self.jobs_data)
        md = generate_markdown_summary(self.parser)
        
        self.assertIn("❌ Failed Jobs", md)
        self.assertIn("job6", md)
        self.assertIn("🏗️ Failed to Build", md)
        self.assertIn("job2", md)

if __name__ == '__main__':
    unittest.main()
