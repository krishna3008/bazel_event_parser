import json
import argparse
import requests
import os
from dataclasses import dataclass
from typing import List, Optional, Dict
from enum import Enum
from tabulate import tabulate

# --- Core Data Structures ---

class Status(Enum):
    PASSED = "PASSED"
    FAILED = "FAILED"
    FAILED_TO_BUILD = "FAILED_TO_BUILD"
    TIMEOUT = "TIMEOUT"
    SKIPPED = "SKIPPED"
    ABORTED = "ABORTED"
    UNKNOWN = "UNKNOWN"

@dataclass
class JobResult:
    name: str
    status: Status
    details: Optional[str] = None
    url: Optional[str] = None
    duration: Optional[float] = None
    stage: Optional[str] = None

# --- Parsers ---

class BazelParser:
    def parse(self, file_path: str) -> List[JobResult]:
        results = []
        with open(file_path, 'r') as f:
            data = json.load(f)
            
        for event in data.get('events', []):
            if 'targetCompleted' not in event:
                continue
                
            info = event['targetCompleted']
            label = info.get('label', '')
            success = info.get('success', False)
            
            # Determine status
            if success:
                status = Status.PASSED
                details = None
            else:
                if event.get('aborted'): # Check top level aborted? No, usually in targetCompleted
                    status = Status.ABORTED
                elif 'cancelled' in info and info['cancelled']:
                    status = Status.ABORTED
                elif 'skipped' in info and info['skipped']:
                    status = Status.SKIPPED
                else:
                    # Check failure detail
                    detail_msg = info.get('failureDetail', {}).get('message', '')
                    if 'failed to build' in detail_msg.lower():
                        status = Status.FAILED_TO_BUILD
                    else:
                        status = Status.FAILED
                    details = detail_msg

            results.append(JobResult(name=label, status=status, details=details, stage="Build"))
        return results

class GitLabParser:
    def __init__(self, url: str, token: str):
        self.url = url.rstrip('/')
        self.headers = {"Authorization": f"Bearer {token}"}

    def fetch_pipeline_jobs(self, project: str, pipeline_iid: str) -> List[JobResult]:
        query = """
        query($project: ID!, $pipeline: ID!) {
          project(fullPath: $project) {
            pipeline(iid: $pipeline) {
              jobs {
                nodes {
                  name
                  stage { name }
                  status
                  duration
                  webUrl
                  failureReason
                }
              }
            }
          }
        }
        """
        resp = requests.post(
            f"{self.url}/api/graphql",
            json={"query": query, "variables": {"project": project, "pipeline": pipeline_iid}},
            headers=self.headers
        )
        resp.raise_for_status()
        data = resp.json()
        
        if "errors" in data:
            raise Exception(f"GraphQL Errors: {data['errors']}")
            
        jobs = []
        nodes = data.get("data", {}).get("project", {}).get("pipeline", {}).get("jobs", {}).get("nodes", [])
        
        for node in nodes:
            gl_status = node.get("status", "").upper()
            reason = node.get("failureReason")
            
            if gl_status == "SUCCESS":
                status = Status.PASSED
            elif gl_status == "SKIPPED":
                status = Status.SKIPPED
            elif gl_status == "CANCELED":
                status = Status.ABORTED
            elif gl_status == "FAILED":
                if reason in ["JOB_EXECUTION_TIMEOUT", "STUCK_OR_TIMEOUT_FAILURE"]:
                    status = Status.TIMEOUT
                elif reason in ["SCRIPT_FAILURE", "RUNNER_SYSTEM_FAILURE"]:
                    status = Status.FAILED_TO_BUILD
                else:
                    status = Status.FAILED
            else:
                status = Status.UNKNOWN
                
            jobs.append(JobResult(
                name=node.get("name"),
                status=status,
                details=reason,
                url=node.get("webUrl"),
                duration=node.get("duration"),
                stage=node.get("stage", {}).get("name")
            ))
        return jobs

    def post_comment(self, project: str, mr_iid: str, body: str):
        # Use REST API for simplicity in posting comments
        import urllib.parse
        pid = urllib.parse.quote(project, safe='')
        url = f"{self.url}/api/v4/projects/{pid}/merge_requests/{mr_iid}/notes"
        resp = requests.post(url, headers=self.headers, json={"body": body})
        resp.raise_for_status()

# --- Reporting ---

class Reporter:
    @staticmethod
    def generate_html(results: List[JobResult]) -> str:
        # Group by status
        grouped = {}
        for r in results:
            grouped.setdefault(r.status, []).append(r)
            
        html = ["<html><head><style>"]
        html.append("body { font-family: sans-serif; }")
        html.append("table { border-collapse: collapse; width: 100%; }")
        html.append("th, td { border: 1px solid #ddd; padding: 8px; text-align: left; }")
        html.append(".PASSED { background: #dff0d8; } .FAILED { background: #f2dede; }")
        html.append(".TIMEOUT { background: #fff3cd; } .SKIPPED { color: #777; }")
        html.append("</style></head><body><h1>CI Report</h1>")
        
        order = [Status.FAILED, Status.FAILED_TO_BUILD, Status.TIMEOUT, Status.PASSED, Status.SKIPPED]
        
        for status in order:
            jobs = grouped.get(status, [])
            if not jobs: continue
            
            html.append(f"<h2>{status.value} ({len(jobs)})</h2>")
            html.append("<table><tr><th>Name</th><th>Stage</th><th>Duration</th><th>Details</th><th>Link</th></tr>")
            for job in jobs:
                row_class = status.name
                link = f"<a href='{job.url}'>Log</a>" if job.url else ""
                html.append(f"<tr class='{row_class}'>")
                html.append(f"<td>{job.name}</td><td>{job.stage}</td><td>{job.duration or ''}</td>")
                html.append(f"<td>{job.details or ''}</td><td>{link}</td></tr>")
            html.append("</table>")
            
        html.append("</body></html>")
        return "".join(html)

    @staticmethod
    def generate_markdown(results: List[JobResult]) -> str:
        grouped = {}
        for r in results:
            grouped.setdefault(r.status, []).append(r)
            
        md = ["### CI Status Report"]
        
        icons = {
            Status.PASSED: "✅", Status.FAILED: "❌", Status.FAILED_TO_BUILD: "🏗️",
            Status.TIMEOUT: "⏱️", Status.SKIPPED: "⏭️", Status.ABORTED: "🛑"
        }
        
        for status, jobs in grouped.items():
            if not jobs: continue
            icon = icons.get(status, "")
            md.append(f"\n#### {icon} {status.value} ({len(jobs)})")
            
            table_data = []
            for job in jobs:
                link = f"[Log]({job.url})" if job.url else ""
                table_data.append([job.name, job.stage, job.details or "", link])
                
            md.append(tabulate(table_data, headers=["Name", "Stage", "Details", "Link"], tablefmt="pipe"))
            
        return "\n".join(md)

# --- Main ---

def main():
    parser = argparse.ArgumentParser(description="Unified CI Tool")
    subparsers = parser.add_subparsers(dest="command", required=True)
    
    # Bazel Command
    p_bazel = subparsers.add_parser("bazel", help="Parse Bazel BEP JSON")
    p_bazel.add_argument("file", help="Path to BEP JSON file")
    p_bazel.add_argument("--html", help="Output HTML file")
    
    # GitLab Command
    p_gitlab = subparsers.add_parser("gitlab", help="Fetch GitLab Pipeline Jobs")
    p_gitlab.add_argument("--url", required=True)
    p_gitlab.add_argument("--token", required=True)
    p_gitlab.add_argument("--project", required=True)
    p_gitlab.add_argument("--pipeline", required=True)
    p_gitlab.add_argument("--mr", help="Post comment to MR IID")
    p_gitlab.add_argument("--html", help="Output HTML file")
    
    args = parser.parse_args()
    
    results = []
    
    if args.command == "bazel":
        bp = BazelParser()
        results = bp.parse(args.file)
        
    elif args.command == "gitlab":
        gp = GitLabParser(args.url, args.token)
        results = gp.fetch_pipeline_jobs(args.project, args.pipeline)
        
        if args.mr:
            md = Reporter.generate_markdown(results)
            print(f"Posting comment to MR {args.mr}...")
            gp.post_comment(args.project, args.mr, md)

    # Output
    if args.html:
        html = Reporter.generate_html(results)
        with open(args.html, "w") as f:
            f.write(html)
        print(f"HTML report saved to {args.html}")
        
    # Console Summary
    print(Reporter.generate_markdown(results))

if __name__ == "__main__":
    main()
