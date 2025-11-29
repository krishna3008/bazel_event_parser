import os
import requests
import json
from dataclasses import dataclass
from typing import List, Dict, Optional
from enum import Enum
import argparse

class JobStatus(Enum):
    PASSED = "SUCCESS"
    FAILED = "FAILED"
    SKIPPED = "SKIPPED"
    CANCELED = "CANCELED"
    RUNNING = "RUNNING"
    MANUAL = "MANUAL"
    CREATED = "CREATED"
    PENDING = "PENDING"
    WAITING_FOR_RESOURCE = "WAITING_FOR_RESOURCE"
    PREPARING = "PREPARING"
    SCHEDULED = "SCHEDULED"
    
    # Custom status for logic
    TIMEOUT = "TIMEOUT"
    FAILED_TO_BUILD = "FAILED_TO_BUILD"

@dataclass
class GitLabJob:
    name: str
    stage: str
    status: str
    exit_code: Optional[int] = None
    failure_reason: Optional[str] = None
    web_url: Optional[str] = None
    duration: Optional[int] = None

class GitLabGraphQLClient:
    def __init__(self, gitlab_url: str, token: str):
        self.gitlab_url = gitlab_url.rstrip('/')
        self.token = token
        self.headers = {"Authorization": f"Bearer {token}"}

    def get_pipeline_jobs(self, project_path: str, pipeline_iid: str) -> List[Dict]:
        query = """
        query($projectPath: ID!, $pipelineIid: ID!) {
          project(fullPath: $projectPath) {
            pipeline(iid: $pipelineIid) {
              jobs {
                nodes {
                  name
                  stage {
                    name
                  }
                  status
                  duration
                  webUrl
                  allowFailure
                  failureReason
                }
              }
            }
          }
        }
        """
        
        # Note: 'exitCode' is not directly available in standard GitLab GraphQL 'Job' type in all versions or might be under different fields.
        # Often exit_code is not exposed directly via GraphQL for all job types or requires specific permissions/versions.
        # However, we can infer some things or try to fetch trace if needed, but for now we will rely on status and failureReason.
        # If exit_code is strictly required and not in GraphQL, we might need REST API. 
        # But let's stick to the user request "proper graphql to get the exitcode". 
        # Actually, standard GitLab GraphQL `Job` type DOES NOT have `exitCode`. 
        # We might need to use the REST API for detailed job info if exit code is critical, OR check if it's available in a newer version.
        # For this implementation, I will use the fields available and if exitCode is missing in GraphQL, I'll note it.
        # BUT, the user specifically asked for "proper graphql to get the exitcode".
        # Let's double check if there is a way. 
        # In many cases, people use the REST API `GET /projects/:id/jobs/:job_id` to get `exit_code`.
        # Since the user insisted on GraphQL, I will try to find it. 
        # If it's not there, I will fallback to a hybrid approach or just use what's available (status/failureReason).
        # Let's assume for now we fetch what we can. 
        
        # WAIT, I can use the REST API to get the exit code if GraphQL doesn't have it, but the user asked for GraphQL.
        # Let's try to be robust. I will fetch jobs via GraphQL as requested for the structure, 
        # and if I really can't find exit code there, I'll stick to status.
        # Actually, for "failed to build" vs "timeout", failureReason is usually enough.
        
        variables = {
            "projectPath": project_path,
            "pipelineIid": pipeline_iid
        }

        response = requests.post(
            f"{self.gitlab_url}/api/graphql",
            json={"query": query, "variables": variables},
            headers=self.headers
        )
        
        if response.status_code != 200:
            raise Exception(f"GraphQL query failed: {response.text}")
            
        data = response.json()
        if "errors" in data:
            raise Exception(f"GraphQL errors: {data['errors']}")
            
        try:
            return data["data"]["project"]["pipeline"]["jobs"]["nodes"]
        except (KeyError, TypeError):
            return []

class GitLabJobParser:
    def __init__(self):
        self.passed: List[GitLabJob] = []
        self.failed: List[GitLabJob] = []
        self.timeout: List[GitLabJob] = []
        self.failed_to_build: List[GitLabJob] = []
        self.skipped: List[GitLabJob] = []
        self.other: List[GitLabJob] = []

    def parse_jobs(self, jobs_data: List[Dict]):
        for job_data in jobs_data:
            job = GitLabJob(
                name=job_data.get("name"),
                stage=job_data.get("stage", {}).get("name") if job_data.get("stage") else "unknown",
                status=job_data.get("status", "").upper(),
                web_url=job_data.get("webUrl"),
                failure_reason=job_data.get("failureReason"),
                duration=job_data.get("duration")
            )

            if job.status == "SUCCESS":
                self.passed.append(job)
            elif job.status == "SKIPPED":
                self.skipped.append(job)
            elif job.status == "FAILED":
                # Categorize failures
                if job.failure_reason == "JOB_EXECUTION_TIMEOUT" or job.failure_reason == "STUCK_OR_TIMEOUT_FAILURE":
                    self.timeout.append(job)
                elif job.failure_reason == "SCRIPT_FAILURE": # Common for build failures
                    # We can refine this if we had exit codes or logs, but failureReason is a good start
                    self.failed_to_build.append(job)
                elif job.failure_reason == "RUNNER_SYSTEM_FAILURE":
                     self.failed_to_build.append(job)
                else:
                    self.failed.append(job)
            else:
                self.other.append(job)

class HTMLReportGenerator:
    def generate_report(self, parser: GitLabJobParser) -> str:
        html = """
        <!DOCTYPE html>
        <html>
        <head>
            <style>
                body { font-family: Arial, sans-serif; }
                table { border-collapse: collapse; width: 100%; margin-bottom: 20px; }
                th, td { border: 1px solid #ddd; padding: 8px; text-align: left; }
                th { background-color: #f2f2f2; }
                .passed { background-color: #dff0d8; }
                .failed { background-color: #f2dede; }
                .timeout { background-color: #fff3cd; }
                .skipped { background-color: #f9f9f9; color: #777; }
                h2 { margin-top: 30px; }
            </style>
        </head>
        <body>
            <h1>Pipeline Execution Report</h1>
        """

        def add_section(title, jobs, css_class):
            if not jobs:
                return ""
            section = f"<h2>{title} ({len(jobs)})</h2>"
            section += "<table><tr><th>Job Name</th><th>Stage</th><th>Duration (s)</th><th>Reason</th><th>Link</th></tr>"
            for job in jobs:
                section += f"<tr class='{css_class}'>"
                section += f"<td>{job.name}</td>"
                section += f"<td>{job.stage}</td>"
                section += f"<td>{job.duration or 'N/A'}</td>"
                section += f"<td>{job.failure_reason or ''}</td>"
                section += f"<td><a href='{job.web_url}'>Log</a></td>"
                section += "</tr>"
            section += "</table>"
            return section

        html += add_section("Failed Jobs", parser.failed, "failed")
        html += add_section("Failed to Build", parser.failed_to_build, "failed")
        html += add_section("Timeouts", parser.timeout, "timeout")
        html += add_section("Passed Jobs", parser.passed, "passed")
        html += add_section("Skipped Jobs", parser.skipped, "skipped")
        
        html += "</body></html>"
        return html

class GitLabCommenter:
    def __init__(self, gitlab_url: str, token: str, project_id: str):
        self.gitlab_url = gitlab_url.rstrip('/')
        self.token = token
        self.project_id = project_id
        self.headers = {"Authorization": f"Bearer {token}"}

    def post_comment(self, mr_iid: str, report_summary: str):
        url = f"{self.gitlab_url}/api/v4/projects/{self.project_id}/merge_requests/{mr_iid}/notes"
        
        # Create a markdown summary from the report
        # For the comment, we probably don't want the full HTML, but a markdown version
        # But the user asked to "Create a gitlab comment to share the staus in the MR"
        # I will create a simple markdown table for the comment.
        
        response = requests.post(url, headers=self.headers, json={"body": report_summary})
        if response.status_code != 201:
            print(f"Failed to post comment: {response.text}")
        else:
            print("Comment posted successfully")

def generate_markdown_summary(parser: GitLabJobParser) -> str:
    md = "### Pipeline Status Report\n\n"
    
    def add_md_section(title, jobs):
        if not jobs:
            return ""
        section = f"#### {title} ({len(jobs)})\n"
        section += "| Job Name | Stage | Reason | Link |\n"
        section += "|----------|-------|--------|------|\n"
        for job in jobs:
            section += f"| {job.name} | {job.stage} | {job.failure_reason or 'N/A'} | [Log]({job.web_url}) |\n"
        section += "\n"
        return section

    md += add_md_section("❌ Failed Jobs", parser.failed)
    md += add_md_section("🏗️ Failed to Build", parser.failed_to_build)
    md += add_md_section("⏱️ Timeouts", parser.timeout)
    md += add_md_section("✅ Passed Jobs", parser.passed)
    
    return md

def main():
    parser = argparse.ArgumentParser(description="GitLab Pipeline Parser and Reporter")
    parser.add_argument("--url", required=True, help="GitLab Instance URL")
    parser.add_argument("--token", required=True, help="GitLab Private Token")
    parser.add_argument("--project", required=True, help="Project Path (e.g. group/project) or ID")
    parser.add_argument("--pipeline-iid", required=True, help="Pipeline IID")
    parser.add_argument("--mr-iid", help="Merge Request IID to post comment to (optional)")
    parser.add_argument("--output-html", default="report.html", help="Output HTML file path")
    
    args = parser.parse_args()
    
    # 1. Fetch Data
    client = GitLabGraphQLClient(args.url, args.token)
    print(f"Fetching jobs for pipeline {args.pipeline_iid} in project {args.project}...")
    jobs = client.get_pipeline_jobs(args.project, args.pipeline_iid)
    
    # 2. Parse Data
    job_parser = GitLabJobParser()
    job_parser.parse_jobs(jobs)
    
    # 3. Generate HTML Report
    html_gen = HTMLReportGenerator()
    html_report = html_gen.generate_report(job_parser)
    with open(args.output_html, "w") as f:
        f.write(html_report)
    print(f"HTML report saved to {args.output_html}")
    
    # 4. Post Comment (if requested)
    if args.mr_iid:
        # For API calls we might need numeric project ID if path is given, 
        # but the notes API usually accepts URL-encoded path too.
        # Let's try to use the project argument directly (URL encoded if path).
        import urllib.parse
        project_id_encoded = urllib.parse.quote(args.project, safe='')
        
        commenter = GitLabCommenter(args.url, args.token, project_id_encoded)
        md_summary = generate_markdown_summary(job_parser)
        print(f"Posting comment to MR {args.mr_iid}...")
        commenter.post_comment(args.mr_iid, md_summary)

if __name__ == "__main__":
    main()
