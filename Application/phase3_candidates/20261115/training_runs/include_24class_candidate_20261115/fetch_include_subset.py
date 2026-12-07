from __future__ import annotations

import csv
import hashlib
import io
import json
import re
import struct
import zlib
import zipfile
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from pathlib import Path

import requests

HERE = Path(__file__).resolve().parent
CANDIDATE = HERE.parent.parent
URL = 'https://zenodo.org/api/records/6674324/files/INCLUDE.zip/content'
TARGET_NEW = {'AFTERNOON', 'CARD', 'HOSPITAL', 'MONEY', 'TRAIN'}

def norm(value: str) -> str:
    return re.sub(r'[^A-Z0-9]', '', value.upper())

def http_range(start: int, end: int) -> bytes:
    response = requests.get(URL, headers={'Range': f'bytes={start}-{end}'}, timeout=120)
    response.raise_for_status()
    if response.status_code != 206:
        raise RuntimeError(f'Range request returned HTTP {response.status_code}')
    expected = end - start + 1
    if len(response.content) != expected:
        raise RuntimeError(f'Range size mismatch: expected {expected}, got {len(response.content)}')
    return response.content

@dataclass
class Entry:
    name: str
    method: int
    compressed: int
    uncompressed: int
    crc32: int
    offset: int
    name_length: int

def parse_directory(data: bytes) -> list[Entry]:
    entries, pos = [], 0
    while pos < len(data):
        if data[pos:pos + 4] != b'PK\x01\x02':
            raise ValueError(f'Bad ZIP central directory signature at {pos}')
        crc = struct.unpack_from('<I', data, pos + 16)[0]
        compressed, uncompressed = struct.unpack_from('<II', data, pos + 20)
        name_length, extra_length, comment_length = struct.unpack_from('<3H', data, pos + 28)
        offset = struct.unpack_from('<I', data, pos + 42)[0]
        method = struct.unpack_from('<H', data, pos + 10)[0]
        name_bytes = data[pos + 46:pos + 46 + name_length]
        name = name_bytes.decode('utf-8')
        entries.append(Entry(name, method, compressed, uncompressed, crc, offset, name_length))
        pos += 46 + name_length + extra_length + comment_length
    return entries

def outer_entries(size: int) -> tuple[dict[str, Entry], int, int, int]:
    tail_start = size - 65536
    tail = http_range(tail_start, size - 1)
    eocd = tail.rfind(b'PK\x05\x06')
    if eocd < 0:
        raise ValueError('Outer ZIP end marker was not found')
    _, _, _, _, _, cd_size, cd_offset, _ = struct.unpack_from('<4s4H2LH', tail, eocd)
    cd = http_range(cd_offset, cd_offset + cd_size - 1)
    entries = {item.name: item for item in parse_directory(cd)}
    return entries, cd_offset, size, tail_start

def local_data_offset(entry: Entry, absolute_offset: int) -> int:
    header = http_range(absolute_offset + entry.offset, absolute_offset + entry.offset + 4095)
    fields = struct.unpack_from('<4s5H3I2H', header, 0)
    name_length, extra_length = fields[-2:]
    local_name = header[30:30 + name_length].decode('utf-8')
    if local_name != entry.name:
        raise ValueError(f'Local/central filename mismatch: {local_name} != {entry.name}')
    return absolute_offset + entry.offset + 30 + name_length + extra_length

def stored_member(entry: Entry, absolute_offset: int) -> tuple[int, bytes]:
    if entry.method != 0 or entry.compressed != entry.uncompressed:
        raise ValueError(f'Expected an uncompressed stored ZIP member: {entry.name}')
    data_offset = local_data_offset(entry, absolute_offset)
    return data_offset, http_range(data_offset, data_offset + entry.compressed - 1)

def main():
    target = json.loads((CANDIDATE / 'vocabulary.json').read_text(encoding='utf-8'))
    labels = {norm(row['gloss']): row['gloss'] for row in target['labels']}
    if not TARGET_NEW.issubset(set(labels.values())):
        raise ValueError('The five new target labels are absent from the project vocabulary')
    response = requests.head(URL, allow_redirects=True, timeout=30)
    response.raise_for_status()
    outer_size = int(response.headers['content-length'])
    outer, outer_cd, _, _ = outer_entries(outer_size)
    pose_entry = outer['INCLUDE/Pose_Signs.zip']
    split_entry = outer['INCLUDE/Train_Test_Split.zip']
    pose_start = local_data_offset(pose_entry, 0)
    split_start = local_data_offset(split_entry, 0)
    _, split_bytes = stored_member(split_entry, 0)
    with zipfile.ZipFile(io.BytesIO(split_bytes)) as zf:
        training_rows = list(csv.DictReader(io.StringIO(zf.read('Train_Test_Split/train_include.csv').decode('utf-8'))))
        test_rows = list(csv.DictReader(io.StringIO(zf.read('Train_Test_Split/test_include.csv').decode('utf-8'))))
    split_by_key = {}
    for split, rows in (('train', training_rows), ('test', test_rows)):
        for row in rows:
            word = re.sub(r'^\d+\.?\s*', '', row['Word'])
            label = labels.get(norm(word))
            if label in TARGET_NEW:
                key = (label, Path(row['Video']).stem.upper())
                if key in split_by_key:
                    raise ValueError(f'Duplicate official split item: {key}')
                split_by_key[key] = split

    pose_tail_start = pose_start + pose_entry.uncompressed - 65536
    pose_tail = http_range(pose_tail_start, pose_start + pose_entry.uncompressed - 1)
    eocd = pose_tail.rfind(b'PK\x05\x06')
    if eocd < 0:
        raise ValueError('Nested pose ZIP end marker was not found')
    _, _, _, _, _, cd_size, cd_offset, _ = struct.unpack_from('<4s4H2LH', pose_tail, eocd)
    pose_cd = http_range(pose_start + cd_offset, pose_start + cd_offset + cd_size - 1)
    entries = parse_directory(pose_cd)
    files_by_label = {label: [] for label in TARGET_NEW}
    for entry in entries:
        if not entry.name.lower().endswith('.pkl'):
            continue
        parts = entry.name.split('/')
        if len(parts) < 4:
            continue
        word = re.sub(r'^\d+\.?\s*', '', parts[-2])
        label = labels.get(norm(word))
        if label not in TARGET_NEW:
            continue
        key = (label, Path(entry.name).stem.upper())
        split = split_by_key.get(key)
        if split:
            files_by_label[label].append((entry, split))
    if any(not files_by_label[label] for label in TARGET_NEW):
        raise ValueError({label: len(items) for label, items in files_by_label.items()})
    if any(not any(split == 'train' for _, split in files_by_label[label]) for label in TARGET_NEW):
        raise ValueError('A target label has no official training clips')
    if any(not any(split == 'test' for _, split in files_by_label[label]) for label in TARGET_NEW):
        raise ValueError('A target label has no official test clips')

    results = []
    def fetch_class(label: str):
        items = sorted(files_by_label[label], key=lambda pair: pair[0].offset)
        first, last = items[0][0], items[-1][0]
        start = pose_start + first.offset
        last_header = http_range(pose_start + last.offset, pose_start + last.offset + 4095)
        local_fields = struct.unpack_from('<4s5H3I2H', last_header, 0)
        last_name_len, last_extra_len = local_fields[-2:]
        end = min(pose_start + cd_offset - 1,
                  pose_start + last.offset + 30 + last_name_len + last_extra_len + last.compressed - 1)
        payload = http_range(start, end)
        output_rows = []
        for entry, split in items:
            rel = pose_start + entry.offset - start
            fields = struct.unpack_from('<4s5H3I2H', payload, rel)
            local_method = fields[3]
            local_name_len, local_extra_len = fields[-2:]
            data_at = rel + 30 + local_name_len + local_extra_len
            if local_method != 0 or entry.method != 0:
                raise ValueError(f'Unexpected compression for {entry.name}')
            content = payload[data_at:data_at + entry.compressed]
            if len(content) != entry.uncompressed or (zlib.crc32(content) & 0xffffffff) != entry.crc32:
                raise ValueError(f'ZIP CRC or size check failed for {entry.name}')
            dest = HERE / 'data' / label / (Path(entry.name).stem + '.pkl')
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(content)
            output_rows.append({'label': label, 'split': split,
                                'source_member': entry.name,
                                'file': str(dest.relative_to(HERE)),
                                'bytes': len(content),
                                'sha256': hashlib.sha256(content).hexdigest()})
        return output_rows

    with ThreadPoolExecutor(max_workers=6) as pool:
        futures = {pool.submit(fetch_class, label): label for label in sorted(TARGET_NEW)}
        for future in as_completed(futures):
            rows = future.result()
            results.extend(rows)
            print(f"Fetched {futures[future]}: {len(rows)} files", flush=True)
    results.sort(key=lambda row: (row['label'], row['split'], row['source_member']))
    summary = {label: {split: sum(row['label'] == label and row['split'] == split for row in results)
                       for split in ('train', 'test')} for label in sorted(TARGET_NEW)}
    manifest = {'dataset': 'INCLUDE / AI4Bharat OpenHands labelled poses',
                'zenodo_record': 'https://zenodo.org/records/6674324',
                'original_dataset_record': 'https://zenodo.org/records/4010759',
                'license': 'CC-BY-4.0', 'target_labels': sorted(TARGET_NEW),
                'official_split_counts': summary, 'files': results}
    (HERE / 'source_manifest.json').write_text(json.dumps(manifest, indent=2) + '\n', encoding='utf-8')
    print(json.dumps({'summary': summary, 'total_files': len(results),
                      'total_bytes': sum(row['bytes'] for row in results)}, indent=2))

if __name__ == '__main__':
    main()
