# sculta-blood (spike, slice 3)

Own Sculta-stack version in Blood: pipe DSL primitives, UV packer with
chart cutting, GLB in/out, collision hulls, preview renderer. Approved
by Rizky 2026-12-27 (slice 1 + slice 2 + slice 3).
Public spike repo: https://github.com/zulcoding/sculta-blood (MIT).
No deploy. Blood is pre-alpha
(0.0.24, #65b46083, verified in Oracle arm64 container); adoption WATCH.
Independent of Dot's spreader ZIP (still unverified); uses a synthetic
spreader-like fixture instead.

## What it does

`sculta-blood <input.obj|input.glb|input.pipe> <output_prefix>` writes:

- `<prefix>_uv.obj` — corner-expanded verts, per-corner `vt` UVs, named parts
- `<prefix>.glb` — binary glTF: one node+mesh per part (names preserved),
  POSITION/NORMAL (flat)/TEXCOORD_0 (packed atlas), u32 indices
- `<prefix>_sheet.png` — 1024x768 4-view contact sheet (iso/front/side/top),
  **uniform scale across all views**
- `<prefix>_hull.glb` — collision hull meshes, one `UCX_<part>` box per part
- `<prefix>_hull.json` — per-part AABB + OBB (center/axes/half extents),
  volumes, hull-vs-bbox and hull-vs-part volume ratios
- `<prefix>_report.txt` — counts, coverage, texel density, bbox, hull stats

UV packer: per-part planar projection (drop smallest bbox axis), then
**chart cutting** — the long axis is segmented so chart aspect <= ~2 and
triangles are clipped at segment boundaries (verts duplicated, fan
triangulated). Charts are shelf-packed (height-desc) into a [0,1]^2 atlas
with padding; uniform scale is binary-searched to the largest fit, so
texel density is uniform by construction.

GLB input: hand-written JSON parser + binary chunk reader. Supports
POSITION (float VEC3), NORMAL, TEXCOORD_0 (float or normalized int),
indices (u8/u16/u32 or non-indexed), interleaved bufferViews (byteStride),
node hierarchy with matrix or TRS transforms, multiple primitives per mesh
(part per primitive). Rejected with a clear error + nonzero exit:
skinning (skins/JOINTS_0/WEIGHTS_0/node skin), morph targets, sparse
accessors, Draco / KHR_mesh_quantization, external buffer URIs, multiple
buffers, non-triangle modes, out-of-range indices/accessors, non-finite
positions. IEEE754 f32 decode/encode is hand-rolled (no bitcast).

Preview renderer: CPU software rasterizer, barycentric fill, depth buffer,
flat shading, per-part palette. PNG written by hand: stored (uncompressed)
zlib + own CRC32/Adler32, so the PNG is large (~2.36 MB at 1024x768).
No external deps at all.

## Pipe DSL (slice 3)

One part per line, ops separated by `|`; `#` comments. Example
(`fixture_spreader.pipe`, same geometry as the OBJ fixture):

```
part(beam_main_left) | beam(12.19, 0.45, 0.30) | at(0, 0.85, -1.05)
part(crossmember_{i}) | box(0.22, 0.32, 1.85) | at(-4.5, 0.80, 0) | repeat(7, 1.5, 0, 0)
part(pin) | cylinder(0.05, 0.4, 12) | at(0, 0.2, 0)
part(arm) | beam(2.0, 0.2, 0.2) | rot(0, 0, 30) | at(1, 0.5, 0)
```

- Primitives (exactly one per part): `box(sx,sy,sz)`, `beam(len,h,w)`
  (same geometry, semantic name), `cylinder(r,h,seg)` axis Y, seg 3..128.
  Box/beam centred at origin.
- Modifiers (each at most once): `at(x,y,z)`, `rot(rx,ry,rz)` degrees,
  `scale(sx,sy,sz)` (>0), `repeat(n,dx,dy,dz)` n 1..1000. Canonical
  transform order regardless of written order: scale -> rot (X then Y
  then Z) -> at -> repeat offset. `{i}` in the name is replaced by the
  repeat index; without it, `_i` is appended when n > 1.
- Rejected with `pipe line N: ...` + nonzero exit: unknown op, wrong
  arg count, missing/duplicate primitive or modifier, non-positive
  sizes/scale, bad numbers, duplicate part names, bad name characters.
- DSL output flows through the same UV pack + GLB + hull + render
  pipeline. On the fixture it is exactly equivalent to the OBJ:
  24 parts, 192 verts, 288 tris in, 1008 tris out, same bbox/coverage.

## Collision hulls (slice 3)

Per part: AABB plus OBB. OBB axes come from PCA — covariance of the
part's *unique* vertices (raw triangle corners duplicate box vertices
unevenly and skew the axes; big parts are stride-sampled to <=600
points for covariance only), symmetric Jacobi eigen decomposition.
Extents are exact projection min/max on those axes, so every part
vertex is inside its OBB by construction (smoke re-checks this from
the JSON numbers independently). Hull mesh is the OBB box itself
(8 corners, 12 tris, `UCX_<part>`), not a tight convex hull: on the
axis-aligned box fixture hull/bbox volume ratio is exactly 1.000
(mean and max); L-shaped or diagonal parts will overestimate, and
the JSON reports the ratio per part so that is visible, not hidden.

## Input formats

OBJ subset: `v x y z`, `o name`, `f a b c` (triangles, 1-based, `a/vt`
accepted, vt ignored). GLB: as above. Pipe DSL: `.pipe`, as above.

## Fixture

`python3 gen_fixture.py fixture_spreader.obj` — invented open-frame
spreader: 24 named box parts, 192 verts, 288 tris, ~12.19 x 2.44 m frame.

## Build / run (verified Oracle arm64 container, Ubuntu 24.04, clang)

```sh
export PATH=$HOME/.blood/bin:$PATH   # blood 0.0.24 (#65b46083)
blood check                          # ok
blood build --release --opt 3 -o sculta-blood
./sculta-blood fixture_spreader.obj out
./sculta-blood fixture_spreader.pipe out_dsl   # DSL, equivalent stats
./sculta-blood out.glb out_rt        # round-trip
python3 smoke.py fixture_spreader.obj out ./sculta-blood
```

Measured 2026-12-27 on that container (shared host, relative numbers):
binary **460,992 B (0.44 MiB)**, runtime **77-81 ms** per run on the
fixture (5 runs each OBJ and DSL, includes PNG+GLB+hull write),
`blood check` ok. Slice 2 was 395,456 B / 72-75 ms; slice 1 was
329,920 B / 70-76 ms.

## Numbers on the fixture

```
input_format=obj parts=24 verts_in=192 tris_in=288 tris_out=1008 charts=72
packed=true uv_tri_area_pct=154.000 chart_coverage_pct=77.000
uv_per_m=0.187394 texel_density_min=0.187394 texel_density_max=0.187394
bbox=12.200x1.975x3.120 image=1024x768 views=iso,front,side,top uniform_scale=true
hulls=24 hull_type=obb_pca hull_ratio_mean=1.000 hull_ratio_max=1.000
```

- **Chart coverage 13.6% (slice 1) -> 77.0% (slice 2)**, target >40% met.
  72 charts from 24 parts; tris 288 -> 1008 after clipping.
- `uv_tri_area_pct=154%` double-counts opposite faces sharing one chart
  (front/back of a box project onto the same rect) — it is not atlas
  occupancy; chart coverage (77%) is the rect occupancy.
- Texel density min=max=0.187 UV/m on this fixture because every
  non-degenerate projected face of a box part is parallel to its chart
  plane; angled faces on real assets will spread this range.
- Round-trip: `out.glb` back in gives parts=24, tris 1008 -> 1008
  (already clipped, no growth), same coverage/bbox, names preserved.
- Extra parser test: interleaved POSITION+NORMAL (stride 24), u16 indices,
  node translation+scale — bbox correctly 2.000x2.000 from a unit quad.

Smoke (`smoke.py`, stdlib only, independent Python GLB parser) asserts:
part names/order, UVs finite in [0,1], coverage >40%, GLB header/chunk
lengths, accessor bounds, index/UV/normal validity, POSITION min/max,
tri count + bbox match across OBJ/GLB, PNG CRC+zlib+non-blank, GLB
round-trip stat match, Draco/sparse/skinning/morph GLBs rejected with
clear errors, hull JSON/GLB (count, UCX names, orthonormal axes, every
fixture vertex inside its AABB and OBB, positive finite volumes), DSL
equivalence vs OBJ, cylinder/rot/scale/repeat sample, and DSL errors
(unknown op, arg count, duplicate name, missing primitive, negative
size, bad number) rejected with line numbers. Result 2026-12-27:
`SMOKE OK parts=24 tris_in=288 hulls=24 hull_ratio_mean=1.000
hull_ratio_max=1.000 tris_out=1008 coverage=77.0% glb_tris=1008
image=1024x768 colours=25 non_bg_px=62390 roundtrip_tris=1008
roundtrip_coverage=77.0 negatives=draco,sparse,skin,morph-rejected
dsl_parts=24 dsl_tris=1008
dsl_negatives=unknown,argc,dup,noprim,negsize,badnum-rejected`.

## Limits

- No CSG/booleans, no PBR/texture bake. Hulls are OBB boxes, not tight
  convex hulls (overestimate on non-box parts; ratio reported per part).
  DSL has no expressions/variables, no hierarchy/groups, no materials;
  rot/scale are per-part only, repeat is linear-only (no mirror/array2d)
- Planar per-part UV: opposite faces share a chart (overlap), seams
  uncontrolled; not an organic unwrap. Chart cutting bounds aspect but
  does not unwrap around the part
- GLB materials/textures/animations/cameras ignored on input, not written
  on output; NORMAL/TEXCOORD_0 input is validated but re-derived
- Corner-expanded output verts (tris x 3); GLB is larger than indexed
  sharing would be (125,672 B on the fixture)
- Flat shading, orthographic, no AA/shadows; PNG stored-uncompressed
- Float text output fixed decimals; f32 encode rounds-to-nearest, no
  subnormal handling on encode (values here are metre-scale)

## Next slices

1. Checker-texture UV preview view; DEFLATE PNG or PPM option
2. Tight convex hull option for non-box parts; DSL mirror/array2d
3. Run on Dot's real spreader GLB once that ZIP is verified; compare
   against Hullyeah UV + Jolteon render
