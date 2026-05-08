"""Disk scanner — walks directory trees and aggregates sizes."""
from __future__ import annotations
import os
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from typing import Callable


@dataclass
class Node:
    name: str
    path: str
    size: int = 0
    is_dir: bool = False
    children: list["Node"] = field(default_factory=list)
    error: str | None = None
    file_count: int = 0  # cumulative

    def to_dict(self, max_depth: int = 2, depth: int = 0) -> dict:
        d = {
            "name": self.name,
            "path": self.path,
            "size": self.size,
            "is_dir": self.is_dir,
            "file_count": self.file_count,
        }
        if self.is_dir and depth < max_depth:
            d["children"] = [c.to_dict(max_depth, depth + 1) for c in self.children]
        elif self.is_dir:
            d["children_count"] = len(self.children)
        if self.error:
            d["error"] = self.error
        return d


def _scan_dir(path: str, on_progress: Callable[[str, int], None] | None = None,
              counter: list[int] | None = None) -> Node:
    """Recursively scan a directory; returns Node with rolled-up sizes."""
    name = os.path.basename(path) or path
    node = Node(name=name, path=path, is_dir=True)
    if counter is None:
        counter = [0]

    try:
        with os.scandir(path) as it:
            for entry in it:
                try:
                    # never follow symlinks/junctions (avoid loops & double counting)
                    if entry.is_symlink():
                        continue
                    if entry.is_file(follow_symlinks=False):
                        try:
                            size = entry.stat(follow_symlinks=False).st_size
                        except OSError:
                            size = 0
                        node.children.append(Node(
                            name=entry.name, path=entry.path,
                            size=size, is_dir=False, file_count=1,
                        ))
                        node.size += size
                        node.file_count += 1
                        counter[0] += 1
                        if on_progress and counter[0] % 1000 == 0:
                            on_progress(path, counter[0])
                    elif entry.is_dir(follow_symlinks=False):
                        child = _scan_dir(entry.path, on_progress, counter)
                        node.children.append(child)
                        node.size += child.size
                        node.file_count += child.file_count
                except (PermissionError, OSError) as e:
                    node.children.append(Node(
                        name=entry.name, path=entry.path,
                        is_dir=False, error=str(e),
                    ))
    except (PermissionError, OSError) as e:
        node.error = str(e)

    node.children.sort(key=lambda c: c.size, reverse=True)
    return node


def scan(root: str, on_progress: Callable[[str, int], None] | None = None,
         parallel_top_level: bool = True) -> Node:
    """Scan a root path. Top-level subdirs scanned in parallel for speed."""
    root = os.path.normpath(root)
    name = os.path.basename(root) or root
    root_node = Node(name=name, path=root, is_dir=True)
    counter = [0]

    try:
        top_entries = list(os.scandir(root))
    except (PermissionError, OSError) as e:
        root_node.error = str(e)
        return root_node

    files, dirs = [], []
    for entry in top_entries:
        try:
            if entry.is_symlink():
                continue
            if entry.is_file(follow_symlinks=False):
                files.append(entry)
            elif entry.is_dir(follow_symlinks=False):
                dirs.append(entry)
        except OSError:
            pass

    for entry in files:
        try:
            size = entry.stat(follow_symlinks=False).st_size
        except OSError:
            size = 0
        root_node.children.append(Node(
            name=entry.name, path=entry.path,
            size=size, is_dir=False, file_count=1,
        ))
        root_node.size += size
        root_node.file_count += 1

    if parallel_top_level and len(dirs) > 1:
        # share counter across threads (best-effort; not exact but fine for UI)
        with ThreadPoolExecutor(max_workers=min(8, len(dirs))) as pool:
            results = list(pool.map(
                lambda e: _scan_dir(e.path, on_progress, counter), dirs
            ))
        for child in results:
            root_node.children.append(child)
            root_node.size += child.size
            root_node.file_count += child.file_count
    else:
        for entry in dirs:
            child = _scan_dir(entry.path, on_progress, counter)
            root_node.children.append(child)
            root_node.size += child.size
            root_node.file_count += child.file_count

    root_node.children.sort(key=lambda c: c.size, reverse=True)
    return root_node


def find_node(node: Node, target_path: str) -> Node | None:
    """Locate a node by absolute path within a tree."""
    target = os.path.normpath(target_path).lower()
    np = os.path.normpath(node.path).lower()
    if np == target:
        return node
    if not node.is_dir:
        return None
    if not target.startswith(np + os.sep) and np != target:
        return None
    for c in node.children:
        cp = os.path.normpath(c.path).lower()
        if target == cp or target.startswith(cp + os.sep):
            r = find_node(c, target_path)
            if r:
                return r
    return None
