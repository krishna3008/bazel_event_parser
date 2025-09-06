# Bazel Build Event Parser

A Python tool for parsing and analyzing Bazel build event protocol JSON files. This tool helps you analyze build results by categorizing targets based on their status (passed, failed, aborted, skipped, failed to build) and generating various report formats.

## Features

- Parse Bazel build event protocol JSON files
- Categorize build targets by status
- Generate reports in multiple formats:
  - Console tables
  - Markdown (for GitHub/GitLab)
  - Email-friendly format
  - CSV export
- Create separate log files for each status type
- Filter and view specific status types
- Skip patterns to exclude specific targets
- Detailed error information capture

## Installation

1. Clone the repository:
```bash
git clone https://github.com/yourusername/bazel-parser.git
cd bazel-parser
```

2. Install the required packages:
```bash
pip install pandas tabulate
```

## Usage

The repository provides two versions of the parser:
- `bazel_parser.py`: Uses the tabulate library for table formatting
- `bazel_parser_simple.py`: Uses custom table formatting without external dependencies

### Basic Usage

```python
from bazel_parser import BazelBuildParser

# Create parser instance
parser = BazelBuildParser()

# Add patterns to skip (optional)
parser.add_skip_pattern("//external/")

# Parse the build events JSON file
parser.parse_json_file("path/to/build-events.json")

# Generate full report
results = parser.generate_report(
    format_type='all',
    output_path='.'
)

# Generate separate log files for each status
status_files = parser.generate_status_logs('.')

# Print specific status types
parser.print_filtered_results(
    status_to_show=['FAILED', 'SKIPPED', 'FAILED_TO_BUILD']
)

# Print all except certain status types
parser.print_filtered_results(
    status_to_hide=['PASSED', 'ABORTED']
)
```

### Report Formats

1. Console Tables:
```python
results = parser.generate_report(format_type='table')
```

2. Markdown (for GitHub/GitLab):
```python
results = parser.generate_report(format_type='markdown')
```

3. Email Format:
```python
results = parser.generate_report(format_type='mail')
```

4. CSV Export:
```python
results = parser.generate_report(format_type='csv', output_path='.')
```

### Filtering Results

You can filter results either by specifying which status types to show or which to hide:

```python
# Show only specific status types
parser.print_filtered_results(
    status_to_show=['FAILED', 'SKIPPED']
)

# Hide specific status types
parser.print_filtered_results(
    status_to_hide=['PASSED', 'ABORTED']
)
```

## License

This project is licensed under the MIT License - see the LICENSE file for details.
