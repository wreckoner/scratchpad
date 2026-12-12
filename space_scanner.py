#!/usr/bin/env python3
"""Recursively display directory contents and their total sizes."""

import argparse
import os


UNITS = ("B", "KB", "MB", "GB", "TB", "PB", "EB")


def format_size(size):
	value = float(size)
	unit = 0
	while value >= 1024 and unit < len(UNITS) - 1:
		value /= 1024
		unit += 1
	return f"{value:.2f} {UNITS[unit]}"


def scan(path, quiet=False):
	"""Return (display tree, total bytes), ignoring unreadable entries."""
	name = os.path.basename(os.path.abspath(path)) or os.path.abspath(path)
	result = {"name": name, "directory": True, "size": 0, "children": []}
	try:
		entries = sorted(os.scandir(path), key=lambda e: (not e.is_dir(follow_symlinks=False), e.name.lower()))
	except OSError as error:
		if not quiet:
			print(f"Warning: cannot read {path}: {error}")
		return result

	for entry in entries:
		try:
			if entry.is_dir(follow_symlinks=False):
				child = scan(entry.path, quiet)
			else:
				child = {
					"name": entry.name,
					"directory": False,
					"size": entry.stat(follow_symlinks=False).st_size,
					"children": [],
				}
			result["children"].append(child)
			result["size"] += child["size"]
		except OSError as error:
			if not quiet:
				print(f"Warning: cannot read {entry.path}: {error}")
	return result


def display(node, prefix="", last=True, root=True, show_files=False, depth=0, max_depth=-1, sort_by_size=False):
	if root:
		print(f"{node['name']}/ ({format_size(node['size'])})")
	else:
		branch = "└── " if last else "├── "
		folder = "/" if node["directory"] else ""
		print(f"{prefix}{branch}{node['name']}{folder} ({format_size(node['size'])})")

	if max_depth != -1 and depth >= max_depth:
		return

	child_prefix = prefix if root else prefix + ("    " if last else "│   ")
	children = [
		child for child in node["children"]
		if show_files or child["directory"]
	]
	if sort_by_size:
		children.sort(key=lambda child: child["size"], reverse=True)
	for index, child in enumerate(children):
		display(
			child,
			child_prefix,
			index == len(children) - 1,
			False,
			show_files,
			depth + 1,
			max_depth,
			sort_by_size,
		)


def main():
	parser = argparse.ArgumentParser(description="Print a recursive directory size tree.")
	parser.add_argument("root", nargs="?", default=".", help="directory to scan (default: current directory)")
	parser.add_argument(
		"-f",
		"--show-files",
		action="store_true",
		help="include files in the tree (file sizes are always included in directory totals)",
	)
	parser.add_argument(
		"-d",
		"--depth",
		type=int,
		default=-1,
		help="maximum tree depth; 0 shows only the root, -1 shows all levels (default: -1)",
	)
	parser.add_argument(
		"-q",
		"--quiet",
		action="store_true",
		help="suppress warnings for unreadable directories and files",
	)
	parser.add_argument(
		"-s",
		"--sort-by-size",
		action="store_true",
		help="sort each folder's contents by size, largest first",
	)
	args = parser.parse_args()
	if not os.path.isdir(args.root):
		parser.error(f"not a directory: {args.root}")
	if args.depth < -1:
		parser.error("--depth must be -1 or greater")
	display(
		scan(args.root, quiet=args.quiet),
		show_files=args.show_files,
		max_depth=args.depth,
		sort_by_size=args.sort_by_size,
	)


if __name__ == "__main__":
	main()
