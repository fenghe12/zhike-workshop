"""Serve actual local media byte ranges for deterministic HTML video seeking."""
import http.server
import re
from pathlib import Path


class RangeRequestHandler(http.server.SimpleHTTPRequestHandler):
    def send_head(self):
        self._selected_range = None
        header = self.headers.get('Range')
        if header is None:
            return super().send_head()
        path = Path(self.translate_path(self.path))
        if not path.is_file():
            self.send_error(404)
            return None
        total = path.stat().st_size
        match = re.fullmatch(r'bytes=(\d*)-(\d*)', header)
        if match is None or not any(match.groups()):
            self.send_error(416, 'Unsupported byte range')
            return None
        left, right = match.groups()
        if left:
            start = int(left)
            end = min(int(right), total - 1) if right else total - 1
        else:
            start, end = max(0, total - int(right)), total - 1
        if not 0 <= start <= end < total:
            self.send_error(416, 'Byte range outside this media file')
            return None
        stream = path.open('rb')
        stream.seek(start)
        self._selected_range = (start, end)
        self.send_response(206)
        self.send_header('Content-Type', self.guess_type(str(path)))
        self.send_header('Accept-Ranges', 'bytes')
        self.send_header('Content-Range', f'bytes {start}-{end}/{total}')
        self.send_header('Content-Length', str(end - start + 1))
        self.send_header('Last-Modified', self.date_time_string(path.stat().st_mtime))
        self.end_headers()
        return stream

    def copyfile(self, source, outputfile):
        if self._selected_range is None:
            return super().copyfile(source, outputfile)
        start, end = self._selected_range
        remaining = end - start + 1
        while remaining:
            block = source.read(min(65536, remaining))
            if not block:
                raise EOFError('Media file ended before the requested byte range')
            outputfile.write(block)
            remaining -= len(block)
