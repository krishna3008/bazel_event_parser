import json
from dataclasses import dataclass
from typing import List, Dict, Optional
import pandas as pd
import csv
from datetime import datetime

@dataclass
class BuildTarget:
    label: str
    status: str
    details: Optional[str] = None

class BazelBuildParser:
    def __init__(self):
        self.passed_targets: List[BuildTarget] = []
        self.failed_targets: List[BuildTarget] = []
        self.aborted_targets: List[BuildTarget] = []
        self.skipped_targets: List[BuildTarget] = []
        self.failed_to_build_targets: List[BuildTarget] = []
        self.skip_patterns: List[str] = []

    def add_skip_pattern(self, pattern: str):
        """Add a pattern to skip certain target labels."""
        self.skip_patterns.append(pattern)

    def should_skip_target(self, label: str) -> bool:
        """Check if a target label should be skipped."""
        return any(pattern in label for pattern in self.skip_patterns)

    def parse_json_file(self, json_file_path: str):
        """Parse the Bazel build event JSON file."""
        with open(json_file_path, 'r') as f:
            data = json.load(f)
            
        # Reset lists before parsing
        self.passed_targets.clear()
        self.failed_targets.clear()
        self.aborted_targets.clear()
        self.skipped_targets.clear()
        self.failed_to_build_targets.clear()

        # Process each build event
        for event in data.get('events', []):
            if 'targetCompleted' in event:
                target_info = event['targetCompleted']
                label = target_info.get('label', '')
                
                if self.should_skip_target(label):
                    continue

                # Get success/failure details
                success = target_info.get('success', False)
                details = None

                if 'failureDetail' in target_info:
                    details = target_info['failureDetail'].get('message', '')

                target = BuildTarget(label=label, status='', details=details)

                if success:
                    target.status = 'PASSED'
                    self.passed_targets.append(target)
                else:
                    if 'cancelled' in target_info and target_info['cancelled']:
                        target.status = 'ABORTED'
                        self.aborted_targets.append(target)
                    elif 'skipped' in target_info and target_info['skipped']:
                        target.status = 'SKIPPED'
                        self.skipped_targets.append(target)
                    elif details and 'failed to build' in details.lower():
                        target.status = 'FAILED_TO_BUILD'
                        self.failed_to_build_targets.append(target)
                    else:
                        target.status = 'FAILED'
                        self.failed_targets.append(target)

    def _create_dataframe(self, targets: List[BuildTarget]) -> pd.DataFrame:
        """Create a pandas DataFrame from a list of BuildTargets."""
        data = {
            'Target Label': [t.label for t in targets],
            'Status': [t.status for t in targets],
            'Details': [t.details for t in targets]
        }
        return pd.DataFrame(data)

    def _format_table(self, df: pd.DataFrame, style: str = 'simple') -> str:
        """Format a DataFrame as a text table with different styles."""
        if df.empty:
            return ""

        # Get column widths
        col_widths = [max(df[col].astype(str).str.len().max(), len(col)) for col in df.columns]
        
        # Create format string based on style
        if style == 'simple':
            separator = ' | '
            border = '-'
            header_sep = '-'
        elif style == 'markdown':
            separator = ' | '
            border = ''
            header_sep = '-'
        else:  # grid
            separator = ' | '
            border = '+'
            header_sep = '='

        # Format the header
        header = separator.join(col.ljust(width) for col, width in zip(df.columns, col_widths))
        
        # Format the separator line
        if style == 'markdown':
            sep_line = separator.join('-' * width for width in col_widths)
        else:
            sep_line = separator.join(header_sep * width for width in col_widths)

        # Format the rows
        rows = []
        for _, row in df.iterrows():
            formatted_row = separator.join(
                str(val).ljust(width) if val is not None else ''.ljust(width)
                for val, width in zip(row, col_widths)
            )
            rows.append(formatted_row)

        # Combine all parts
        table_parts = [header, sep_line] + rows
        result = '\n'.join(table_parts)

        if style == 'grid':
            # Add top and bottom borders for grid style
            width = len(table_parts[0])
            result = f"{'-' * width}\n{result}\n{'-' * width}"

        return result

    def print_filtered_results(self, status_to_show: List[str] = None, status_to_hide: List[str] = None):
        """
        Print results for specific status types.
        
        Args:
            status_to_show: List of status types to show (e.g., ['FAILED', 'SKIPPED'])
                          If None, all status types except those in status_to_hide will be shown
            status_to_hide: List of status types to hide (e.g., ['PASSED', 'ABORTED'])
                          Only used if status_to_show is None
        """
        all_targets = {
            'Passed Targets': self.passed_targets,
            'Failed Targets': self.failed_targets,
            'Aborted Targets': self.aborted_targets,
            'Skipped Targets': self.skipped_targets,
            'Failed to Build Targets': self.failed_to_build_targets
        }

        # Determine which status types to show
        if status_to_show:
            status_to_show = [s.upper() for s in status_to_show]
        elif status_to_hide:
            status_to_hide = [s.upper() for s in status_to_hide]
            status_to_show = [s.split()[0].upper() for s in all_targets.keys() 
                            if s.split()[0].upper() not in status_to_hide]
        else:
            status_to_show = [s.split()[0].upper() for s in all_targets.keys()]

        print("\n=== Filtered Results ===")
        for category, targets in all_targets.items():
            status_type = category.split()[0].upper()
            if status_type in status_to_show and targets:
                print(f"\n{category}:")
                df = self._create_dataframe(targets)
                print(self._format_table(df, 'grid'))

    def generate_status_logs(self, output_path: str) -> Dict[str, str]:
        """
        Generate separate log files for each status type.
        
        Args:
            output_path: Directory where log files will be created
        
        Returns:
            Dict mapping status types to their log file paths
        """
        timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
        status_files = {}
        
        all_targets = {
            'Passed Targets': self.passed_targets,
            'Failed Targets': self.failed_targets,
            'Aborted Targets': self.aborted_targets,
            'Skipped Targets': self.skipped_targets,
            'Failed to Build Targets': self.failed_to_build_targets
        }

        for category, targets in all_targets.items():
            if not targets:  # Skip empty categories
                continue
                
            status_type = category.split()[0].upper()
            status_file = f"{output_path}/bazel_build_{status_type.lower()}_{timestamp}.log"
            
            with open(status_file, 'w') as f:
                f.write(f"=== {category} ===\n\n")
                
                # Create a DataFrame for this status
                df = self._create_dataframe(targets)
                # Format as a table
                table = self._format_table(df, 'grid')
                f.write(table)
                
                # Add detailed information
                f.write("\n\nDetailed Information:\n")
                for target in targets:
                    f.write(f"\nTarget: {target.label}")
                    f.write(f"\nStatus: {target.status}")
                    if target.details:
                        f.write(f"\nDetails: {target.details}")
                    f.write("\n" + "-"*50 + "\n")
            
            status_files[status_type] = status_file
            
        return status_files

    def generate_report(self, format_type: str = 'all', output_path: Optional[str] = None,
                    exclude_status: List[str] = None, separate_logs: bool = False):
        """
        Generate a report in the specified format.
        format_type: 'table', 'markdown', 'mail', 'csv', or 'all'
        output_path: Path to save the CSV file (required for CSV format)
        exclude_status: List of status types to exclude from the report (e.g., ['PASSED', 'ABORTED'])
        separate_logs: If True, creates separate log files for each status type
        """
        exclude_status = exclude_status or []
        all_targets = {
            'Passed Targets': self.passed_targets,
            'Failed Targets': self.failed_targets,
            'Aborted Targets': self.aborted_targets,
            'Skipped Targets': self.skipped_targets,
            'Failed to Build Targets': self.failed_to_build_targets
        }

        results = {}

        if format_type in ['table', 'all']:
            tables = {}
            for category, targets in all_targets.items():
                if targets:  # Only create tables for non-empty categories
                    df = self._create_dataframe(targets)
                    tables[category] = self._format_table(df, 'grid')
            results['table'] = tables

        if format_type in ['markdown', 'all']:
            md_content = []
            for category, targets in all_targets.items():
                if targets:
                    df = self._create_dataframe(targets)
                    md_content.append(f"### {category}")
                    md_content.append(self._format_table(df, 'markdown'))
                    md_content.append("")  # Empty line for readability
            results['markdown'] = "\n".join(md_content)

        if format_type in ['mail', 'all']:
            mail_content = []
            for category, targets in all_targets.items():
                if targets:
                    df = self._create_dataframe(targets)
                    mail_content.append(f"{category}:")
                    mail_content.append(self._format_table(df, 'simple'))
                    mail_content.append("")  # Empty line for readability
            results['mail'] = "\n".join(mail_content)

        if format_type in ['csv', 'all'] and output_path:
            timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
            
            # Main CSV file with all results (excluding filtered statuses)
            csv_file = f"{output_path}/bazel_build_results_{timestamp}.csv"
            with open(csv_file, 'w', newline='') as f:
                writer = csv.writer(f)
                writer.writerow(['Category', 'Target Label', 'Status', 'Details'])
                
                for category, targets in all_targets.items():
                    status_type = category.split()[0].upper()  # Extract status from category name
                    if status_type not in exclude_status:
                        for target in targets:
                            writer.writerow([category, target.label, target.status, target.details])
            
            results['csv'] = csv_file

            # Create separate log files for each status if requested
            if separate_logs and output_path:
                status_files = {}
                for category, targets in all_targets.items():
                    if not targets:  # Skip empty categories
                        continue
                        
                    status_type = category.split()[0].upper()  # Extract status from category name
                    if status_type not in exclude_status:
                        # Create separate log file for each status
                        status_file = f"{output_path}/bazel_build_{status_type.lower()}_{timestamp}.log"
                        with open(status_file, 'w') as f:
                            f.write(f"=== {category} ===\n\n")
                            
                            # Create a DataFrame for this status
                            df = self._create_dataframe(targets)
                            # Format as a simple table
                            table = self._format_table(df, 'simple')
                            f.write(table)
                            
                            # Add detailed information
                            f.write("\n\nDetailed Information:\n")
                            for target in targets:
                                f.write(f"\nTarget: {target.label}")
                                f.write(f"\nStatus: {target.status}")
                                if target.details:
                                    f.write(f"\nDetails: {target.details}")
                                f.write("\n" + "-"*50 + "\n")
                        
                        status_files[status_type] = status_file
                
                results['status_logs'] = status_files

        # Filter out excluded statuses from all results
        filtered_results = {}
        for key, value in results.items():
            if key in ['table', 'markdown', 'mail']:
                if isinstance(value, dict):
                    filtered_results[key] = {
                        cat: table for cat, table in value.items()
                        if cat.split()[0].upper() not in exclude_status
                    }
                else:
                    # For markdown and mail formats, recreate the content without excluded statuses
                    content_parts = []
                    for category, targets in all_targets.items():
                        if targets and category.split()[0].upper() not in exclude_status:
                            df = self._create_dataframe(targets)
                            if key == 'markdown':
                                content_parts.append(f"### {category}")
                                content_parts.append(self._format_table(df, 'markdown'))
                            else:  # mail
                                content_parts.append(f"{category}:")
                                content_parts.append(self._format_table(df, 'simple'))
                            content_parts.append("")
                    filtered_results[key] = "\n".join(content_parts)
            else:
                filtered_results[key] = value

        return filtered_results

# Example usage:
if __name__ == "__main__":
    # Create parser instance
    parser = BazelBuildParser()
    
    # Add any patterns to skip (optional)
    parser.add_skip_pattern("//external/")
    
    # Parse the build events JSON file
    parser.parse_json_file("path/to/build-events.json")
    
    # Generate the full report (all statuses)
    results = parser.generate_report(
        format_type='all',
        output_path='.'
    )
    
    # Print all results
    print("\n=== Full Results ===")
    if 'table' in results:
        for category, table in results['table'].items():
            print(f"\n{category}:")
            print(table)
    
    # Generate separate log files
    status_files = parser.generate_status_logs('.')
    
    # Print information about log files
    print("\n=== Separate Log Files ===")
    for status, filepath in status_files.items():
        print(f"{status}: {filepath}")
    
    # Print only failed and skipped targets
    print("\n=== Failed and Skipped Targets ===")
    parser.print_filtered_results(
        status_to_show=['FAILED', 'SKIPPED', 'FAILED_TO_BUILD']
    )
    
    # Alternative: print all except passed and aborted
    print("\n=== All Except Passed and Aborted ===")
    parser.print_filtered_results(
        status_to_hide=['PASSED', 'ABORTED']
    )
