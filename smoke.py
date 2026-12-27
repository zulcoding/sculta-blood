#!/usr/bin/env python3
"""Smoke asserts for sculta-blood slice 3 outputs (stdlib only).

Usage: smoke.py [fixture.obj] [out_prefix] [binary]
Checks (independent Python parsing, not Blood self-report):
- UV OBJ: part names preserved, corner-expanded verts, UVs finite in [0,1],
  chart coverage from report > 40%
- GLB out: header/chunk lengths, JSON structure, accessor/bufferView bounds,
  POSITION/NORMAL/TEXCOORD_0/indices validity, UV range, index range,
  part names + tri count + bbox match the UV OBJ / fixture
- PNG: chunk CRCs, zlib decode, non-blank
- If binary given: GLB round-trip (out.glb -> out_rt) stats match, and
  unsupported GLBs (Draco extension, sparse accessor, skinning) are
  rejected with a clear error and nonzero exit.
- Hulls: <prefix>_hull.json + <prefix>_hull.glb (UCX_<part> meshes);
  every fixture vertex inside its part AABB and OBB (from JSON numbers,
  recomputed here), hull count == part count, volumes positive/finite.
- DSL: fixture_spreader.pipe through the binary gives same part names,
  tri counts, bbox and coverage as the OBJ fixture; cylinder/rot/scale
  sample works; unknown op / wrong arg count / duplicate name /
  missing primitive rejected with a line number.
"""
import json
import math
import struct
import os
import subprocess
import sys
import zlib

fixture = sys.argv[1] if len(sys.argv) > 1 else "fixture_spreader.obj"
prefix = sys.argv[2] if len(sys.argv) > 2 else "out"
binary = sys.argv[3] if len(sys.argv) > 3 else None


def parse_obj(path):
    names, verts, uvs, faces = [], [], [], []
    for line in open(path):
        t = line.split()
        if not t:
            continue
        if t[0] == "o":
            names.append(t[1])
        elif t[0] == "v":
            verts.append(tuple(float(x) for x in t[1:4]))
        elif t[0] == "vt":
            uvs.append((float(t[1]), float(t[2])))
        elif t[0] == "f":
            faces.append([tok.split("/") for tok in t[1:4]])
    return names, verts, uvs, faces


def bbox(verts):
    return tuple(max(v[i] for v in verts) - min(v[i] for v in verts) for i in range(3))


def parse_obj_parts(path):
    """name -> [verts] using face indices (fixture OBJ)."""
    names, verts, parts = [], [], {}
    cur = None
    for line in open(path):
        t = line.split()
        if not t:
            continue
        if t[0] == "o":
            cur = t[1]
            names.append(cur)
            parts[cur] = []
        elif t[0] == "v":
            verts.append(tuple(float(x) for x in t[1:4]))
        elif t[0] == "f" and cur is not None:
            for tok in t[1:4]:
                parts[cur].append(verts[int(tok.split("/")[0]) - 1])
    return names, parts


def validate_hulls(prefix, fixture_path, expect_names):
    """Independent hull check from JSON + hull GLB, not Blood self-report."""
    doc = json.load(open(prefix + "_hull.json"))
    assert doc["hull_type"] == "obb_pca", doc.get("hull_type")
    entries = doc["parts"]
    assert [e["name"] for e in entries] == expect_names, \
        [e["name"] for e in entries]
    _, part_verts = parse_obj_parts(fixture_path)
    ratios = []
    for e in entries:
        assert e["hull_mesh"] == "UCX_" + e["name"]
        aabb, obb = e["aabb"], e["obb"]
        for vol in (aabb["volume"], obb["volume"], e["part_volume"]):
            assert math.isfinite(vol) and vol > 0, (e["name"], vol)
        assert math.isfinite(e["hull_vs_bbox_volume"]) \
            and e["hull_vs_bbox_volume"] > 0
        ratios.append(e["hull_vs_bbox_volume"])
        axes = obb["axes"]
        for ax in axes:
            assert abs(math.sqrt(sum(c * c for c in ax)) - 1.0) < 0.001, ax
        for i in range(3):
            for j in range(i + 1, 3):
                dot = sum(axes[i][k] * axes[j][k] for k in range(3))
                assert abs(dot) < 0.001, (e["name"], i, j, dot)
        half = obb["half_extents"]
        assert all(h > 0 and math.isfinite(h) for h in half)
        # OBB volume consistent with half extents
        assert abs(8 * half[0] * half[1] * half[2] - obb["volume"]) \
            < 0.01 * max(1.0, obb["volume"])
        verts = part_verts[e["name"]]
        assert verts, e["name"]
        for v in verts:
            for k in range(3):
                assert aabb["min"][k] - 0.001 <= v[k] <= aabb["max"][k] + 0.001, \
                    (e["name"], v, aabb)
            d = [v[k] - obb["center"][k] for k in range(3)]
            for k in range(3):
                proj = sum(d[m] * axes[k][m] for m in range(3))
                assert abs(proj) <= half[k] + 0.001, \
                    (e["name"], v, k, proj, half[k])
    hull_names, hull_tris, hull_bbox = validate_glb(
        prefix + "_hull.glb", ["UCX_" + n for n in expect_names])
    assert hull_tris == len(expect_names) * 12, hull_tris
    return ratios


def parse_glb(path):
    data = open(path, "rb").read()
    assert len(data) >= 20, "glb too small"
    magic, version, length = struct.unpack("<III", data[:12])
    assert magic == 0x46546C67, hex(magic)
    assert version == 2
    assert length == len(data), (length, len(data))
    off, js, binchunk = 12, None, None
    while off + 8 <= length:
        clen, ctype = struct.unpack("<II", data[off:off + 8])
        assert off + 8 + clen <= length, "chunk overrun"
        chunk = data[off + 8:off + 8 + clen]
        if ctype == 0x4E4F534A:
            js = json.loads(chunk.decode("utf-8"))
        elif ctype == 0x004E4942:
            binchunk = chunk
        off += 8 + clen
    assert off == length, (off, length)
    assert js is not None and binchunk is not None
    assert js["asset"]["version"] == "2.0"
    assert js["buffers"][0]["byteLength"] == len(binchunk)
    return js, binchunk


COMP = {5120: ("b", 1), 5121: ("B", 1), 5122: ("h", 2),
        5123: ("H", 2), 5125: ("I", 4), 5126: ("f", 4)}
NCOMP = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4}


def read_accessor(js, binchunk, ai):
    acc = js["accessors"][ai]
    bv = js["bufferViews"][acc["bufferView"]]
    fmt, cs = COMP[acc["componentType"]]
    nc = NCOMP[acc["type"]]
    stride = bv.get("byteStride", cs * nc)
    base = bv.get("byteOffset", 0) + acc.get("byteOffset", 0)
    assert base + (acc["count"] - 1) * stride + cs * nc <= len(binchunk), \
        f"accessor {ai} overruns BIN"
    assert base + acc["count"] * cs * nc <= bv.get("byteOffset", 0) + bv["byteLength"] \
        or stride != cs * nc, f"accessor {ai} overruns bufferView"
    out = []
    for i in range(acc["count"]):
        vals = struct.unpack_from("<" + fmt * nc, binchunk, base + i * stride)
        out.append(vals[0] if nc == 1 else vals)
    return out


def validate_glb(path, expect_names=None):
    js, binchunk = parse_glb(path)
    names, total_tris, all_pos = [], 0, []
    for node in js["nodes"]:
        mesh = js["meshes"][node["mesh"]]
        names.append(node.get("name", mesh.get("name", "")))
        assert mesh.get("name") == names[-1]
        for prim in mesh["primitives"]:
            attrs = prim["attributes"]
            pos = read_accessor(js, binchunk, attrs["POSITION"])
            nrm = read_accessor(js, binchunk, attrs["NORMAL"])
            uv = read_accessor(js, binchunk, attrs["TEXCOORD_0"])
            idx = read_accessor(js, binchunk, prim["indices"])
            assert len(pos) == len(nrm) == len(uv)
            assert len(idx) % 3 == 0
            assert all(0 <= i < len(pos) for i in idx)
            assert all(math.isfinite(c) for p in pos for c in p)
            for u, v in uv:
                assert math.isfinite(u) and math.isfinite(v)
                assert -0.001 <= u <= 1.001 and -0.001 <= v <= 1.001, (u, v)
            for n in nrm:
                ln = math.sqrt(sum(c * c for c in n))
                assert abs(ln - 1.0) < 0.01, n
            acc = js["accessors"][attrs["POSITION"]]
            for i in range(3):
                assert abs(acc["min"][i] - min(p[i] for p in pos)) < 0.001
                assert abs(acc["max"][i] - max(p[i] for p in pos)) < 0.001
            total_tris += len(idx) // 3
            all_pos.extend(pos)
    if expect_names is not None:
        assert names == expect_names, (names, expect_names)
    return names, total_tris, bbox(all_pos)


in_names, in_verts, _, in_faces = parse_obj(fixture)
out_names, out_verts, uvs, out_faces = parse_obj(prefix + "_uv.obj")
assert out_names == in_names, (out_names, in_names)
assert len(out_faces) >= len(in_faces), "chart cutting should not lose tris"
assert len(out_verts) == len(out_faces) * 3, "corner-expanded verts"
assert len(uvs) == len(out_faces) * 3
for u, v in uvs:
    assert math.isfinite(u) and math.isfinite(v)
    assert -0.001 <= u <= 1.001 and -0.001 <= v <= 1.001, (u, v)
for d_in, d_out in zip(bbox(in_verts), bbox(out_verts)):
    assert abs(d_in - d_out) < 0.01, (bbox(in_verts), bbox(out_verts))

report = open(prefix + "_report.txt").read()
assert "packed=true" in report and "chart_coverage_pct=" in report, report
coverage = float(report.split("chart_coverage_pct=")[1].split()[0])
assert coverage > 40.0, f"chart coverage {coverage} <= 40"

glb_names, glb_tris, glb_bbox = validate_glb(prefix + ".glb", in_names)
assert glb_tris == len(out_faces), (glb_tris, len(out_faces))
for d_in, d_glb in zip(bbox(in_verts), glb_bbox):
    assert abs(d_in - d_glb) < 0.01, (bbox(in_verts), glb_bbox)

hull_ratios = validate_hulls(prefix, fixture, in_names)

data = open(prefix + "_sheet.png", "rb").read()
assert data[:8] == b"\x89PNG\r\n\x1a\n"
pos, idat, w, h = 8, b"", None, None
while pos < len(data):
    (length,) = struct.unpack(">I", data[pos:pos + 4])
    kind = data[pos + 4:pos + 8]
    chunk = data[pos + 8:pos + 8 + length]
    (crc,) = struct.unpack(">I", data[pos + 8 + length:pos + 12 + length])
    assert zlib.crc32(kind + chunk) & 0xFFFFFFFF == crc, kind
    if kind == b"IHDR":
        w, h = struct.unpack(">II", chunk[:8])
    elif kind == b"IDAT":
        idat += chunk
    pos += 12 + length
raw = zlib.decompress(idat)
assert len(raw) == h * (1 + w * 3), (len(raw), w, h)
pixels, non_bg = set(), 0
for row in range(h):
    line = raw[row * (1 + w * 3) + 1:(row + 1) * (1 + w * 3)]
    for i in range(0, len(line), 3):
        px = line[i:i + 3]
        pixels.add(px)
        if px != b"\x1c\x1c\x1c":
            non_bg += 1
assert len(pixels) >= 8 and non_bg > w * h * 0.01

extra = ""
if binary:
    # round-trip: GLB out -> GLB in -> outputs, stats must match
    r = subprocess.run([binary, prefix + ".glb", prefix + "_rt"],
                       capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    rt_names, rt_tris, rt_bbox = validate_glb(prefix + "_rt.glb", in_names)
    assert rt_tris == glb_tris, (rt_tris, glb_tris)
    for a, b in zip(glb_bbox, rt_bbox):
        assert abs(a - b) < 0.01
    rt_report = open(prefix + "_rt_report.txt").read()
    rt_cov = float(rt_report.split("chart_coverage_pct=")[1].split()[0])
    assert rt_cov > 40.0
    extra = f" roundtrip_tris={rt_tris} roundtrip_coverage={rt_cov:.1f}"

    # negative tests: unsupported features rejected clearly
    def make_glb(js_obj):
        jb = json.dumps(js_obj).encode()
        jb += b" " * (-len(jb) % 4)
        bb = b"\x00" * 64
        total = 12 + 8 + len(jb) + 8 + len(bb)
        return (struct.pack("<III", 0x46546C67, 2, total)
                + struct.pack("<II", len(jb), 0x4E4F534A) + jb
                + struct.pack("<II", len(bb), 0x004E4942) + bb)

    base = {"asset": {"version": "2.0"}, "scene": 0,
            "scenes": [{"nodes": [0]}], "nodes": [{"mesh": 0, "name": "x"}],
            "meshes": [{"name": "x", "primitives": [
                {"attributes": {"POSITION": 0}, "indices": 1}]}],
            "accessors": [
                {"bufferView": 0, "componentType": 5126, "count": 3, "type": "VEC3"},
                {"bufferView": 0, "componentType": 5125, "count": 3, "type": "SCALAR"}],
            "bufferViews": [{"buffer": 0, "byteOffset": 0, "byteLength": 64}],
            "buffers": [{"byteLength": 64}]}
    cases = []
    draco = json.loads(json.dumps(base))
    draco["extensionsUsed"] = ["KHR_draco_mesh_compression"]
    cases.append(("draco", draco, "Draco"))
    sparse = json.loads(json.dumps(base))
    sparse["accessors"][0]["sparse"] = {"count": 1, "indices": {}, "values": {}}
    cases.append(("sparse", sparse, "sparse"))
    skin = json.loads(json.dumps(base))
    skin["meshes"][0]["primitives"][0]["attributes"]["JOINTS_0"] = 0
    cases.append(("skin", skin, "skinning"))
    morph = json.loads(json.dumps(base))
    morph["meshes"][0]["primitives"][0]["targets"] = [{"POSITION": 0}]
    cases.append(("morph", morph, "morph"))
    for name, js_obj, needle in cases:
        path = f"{prefix}_bad_{name}.glb"
        open(path, "wb").write(make_glb(js_obj))
        r = subprocess.run([binary, path, prefix + "_bad"],
                           capture_output=True, text=True)
        assert r.returncode != 0, f"{name} not rejected"
        assert needle.lower() in (r.stderr + r.stdout).lower(), \
            f"{name}: unclear error {r.stderr!r}"
    extra += " negatives=draco,sparse,skin,morph-rejected"

    # DSL equivalence: fixture_spreader.pipe == fixture OBJ stats
    dsl_path = os.path.join(os.path.dirname(os.path.abspath(fixture)),
                            "fixture_spreader.pipe")
    assert os.path.exists(dsl_path), dsl_path
    r = subprocess.run([binary, dsl_path, prefix + "_dsl"],
                       capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    dsl_report = open(prefix + "_dsl_report.txt").read()
    assert "input_format=pipe" in dsl_report, dsl_report
    for key in ("parts=", "verts_in=", "tris_in=", "tris_out=", "charts="):
        want = report.split(key)[1].split()[0]
        got = dsl_report.split(key)[1].split()[0]
        assert got == want, (key, got, want)
    dsl_cov = float(dsl_report.split("chart_coverage_pct=")[1].split()[0])
    assert abs(dsl_cov - coverage) < 0.01, (dsl_cov, coverage)
    dsl_names, dsl_tris, dsl_bbox = validate_glb(prefix + "_dsl.glb", in_names)
    assert dsl_tris == glb_tris
    for a, b in zip(glb_bbox, dsl_bbox):
        assert abs(a - b) < 0.01, (glb_bbox, dsl_bbox)
    validate_hulls(prefix + "_dsl", fixture, in_names)

    # DSL primitives sample: cylinder + rot + scale + repeat auto-suffix
    sample = prefix + "_sample.pipe"
    open(sample, "w").write(
        "# sample\n"
        "part(pin) | cylinder(0.05, 0.4, 12) | at(0, 0.2, 0)\n"
        "part(arm) | beam(2.0, 0.2, 0.2) | rot(0, 0, 30) | at(1, 0.5, 0)\n"
        "part(foot) | box(0.3, 0.1, 0.3) | scale(1, 2, 1) | at(-1, 0.1, 0)"
        " | repeat(3, 0.5, 0, 0)\n")
    r = subprocess.run([binary, sample, prefix + "_sample"],
                       capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    s_names, s_tris, _ = validate_glb(
        prefix + "_sample.glb", ["pin", "arm", "foot_0", "foot_1", "foot_2"])
    assert s_tris > 0
    s_hull = json.load(open(prefix + "_sample_hull.json"))
    assert len(s_hull["parts"]) == 5
    for e in s_hull["parts"]:
        assert e["obb"]["volume"] > 0 and math.isfinite(e["obb"]["volume"])
        assert e["hull_vs_bbox_volume"] > 0

    # DSL negative tests: clear error with line number
    dsl_bad = [
        ("unknown", "part(a) | box(1,1,1)\npart(b) | frobnicate(1)\n", "line 2"),
        ("argc", "part(a) | box(1,1)\n", "line 1"),
        ("dup", "part(a) | box(1,1,1)\npart(a) | box(2,2,2)\n", "line 2"),
        ("noprim", "part(a) | at(0,0,0)\n", "line 1"),
        ("negsize", "part(a) | box(-1,1,1)\n", "line 1"),
        ("badnum", "part(a) | box(x,1,1)\n", "line 1"),
    ]
    for name, text, needle in dsl_bad:
        path = f"{prefix}_bad_{name}.pipe"
        open(path, "w").write(text)
        r = subprocess.run([binary, path, prefix + "_bad"],
                           capture_output=True, text=True)
        assert r.returncode != 0, f"dsl {name} not rejected"
        assert needle in (r.stderr + r.stdout), \
            f"dsl {name}: unclear error {r.stderr!r}"
    extra += (f" dsl_parts={len(dsl_names)} dsl_tris={dsl_tris}"
              f" dsl_negatives=unknown,argc,dup,noprim,negsize,badnum-rejected")

print(f"SMOKE OK parts={len(out_names)} tris_in={len(in_faces)} "
      f"hulls={len(hull_ratios)} "
      f"hull_ratio_mean={sum(hull_ratios)/len(hull_ratios):.3f} "
      f"hull_ratio_max={max(hull_ratios):.3f} "
      f"tris_out={len(out_faces)} coverage={coverage:.1f}% "
      f"glb_tris={glb_tris} image={w}x{h} colours={len(pixels)} "
      f"non_bg_px={non_bg}{extra}")
print(report.strip())
