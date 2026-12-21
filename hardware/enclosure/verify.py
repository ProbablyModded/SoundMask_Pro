"""Read the exported STEP and binary STLs back from disk; check fit in mm."""
from itertools import combinations
import struct

import numpy as np
from scipy.sparse import coo_matrix
from scipy.sparse.csgraph import connected_components
import cadquery as cq
import enclosure as m


def check_mesh(name, target):
    path = m.HERE / f"SoundMask-{name}.stl"
    data = np.fromfile(path, dtype=m.STL, offset=84)
    with path.open("rb") as file:
        file.seek(80)
        assert struct.unpack("<I", file.read(4))[0] == len(data)
    tri = data["f1"].astype(float)
    v, ids = np.unique(tri.reshape(-1,3), axis=0, return_inverse=True)
    ids = ids.reshape(-1,3)
    a,b,c = tri.transpose(1,0,2)
    normal = np.cross(b-a,c-a)
    assert (np.linalg.norm(normal,axis=1)>1e-9).all()
    assert (np.einsum("ij,ij->i", normal, data["f0"])>0).all()
    edges = np.vstack([ids[:,i] for i in [[0,1],[1,2],[2,0]]])
    lo,hi = np.sort(edges,axis=1).T
    key = hi*len(v)+lo
    sel = edges[:,0] == lo
    assert np.array_equal(np.sort(key[sel]),np.sort(key[~sel]))
    assert len(np.unique(key))==len(edges)//2
    # Require a single connected surface, not just topologically closed triangles.
    graph = coo_matrix((np.ones(len(lo)),(lo,hi)),shape=(len(v),len(v)))
    assert connected_components(graph,directed=False,return_labels=False)==1
    vol = np.einsum("ij,ij",a,normal)/6
    assert abs(vol-target.Volume())/vol < .001
    dims = np.ptp(v,axis=0)
    assert v[:,2].min()==0 and dims.max()<=220
    print(f"{name}: {len(tri):,} triangles, one closed oriented mesh, {dims.round(3)} mm, {vol/1000:.2f} cm3 of solid.")


def envelopes():
    b,d = m.box,m.disk
    parts = {
        "Power bay": b(m.BRICK_X,m.BRICK_Y,m.BAY_L,m.BAY_W,m.DECK_Z,m.BAY_H),
        "Pi board + component allowance": b(m.PI_X,m.PI_Y+42.5,56,85,10,22),
        "Volbox, front-facing": b(m.VX,m.CY,m.VOL_W,m.VOL_H,m.VOL_REAR,m.VOL_DEPTH),
        "Volume knob sweep": d(m.VX,m.CY,m.KNOB_D/2,m.JOIN,m.VOL_TOTAL-m.VOL_DEPTH),
        "ESP32": b(89,45,22.69,17.99,m.DECK_Z,10),
        "Momentary barrel": d(m.BX,m.CY,m.BUTTON_BARREL/2,m.DEPTH-m.BODY_L,m.BODY_L),
        "Button face allowance": d(m.BX,m.CY,m.NUT_OD/2,m.DEPTH,3),
        "Button insulator": d(m.BX,m.CY,5.5,m.DEPTH-m.BODY_L-m.INSULATOR_L,m.INSULATOR_L),
        "Button nut sweep": m.ring(m.BX,m.CY,m.NUT_OD/2,m.BUTTON_BARREL/2+.01,m.JOIN-3,3),
        "LED matrix": d(0,m.LY,m.MATRIX_OD/2,m.LED_BACK,m.MATRIX_T),
        "Wire space behind matrix": d(0,m.LY,m.MATRIX_OD/2,m.LED_BACK-10,10),
        "Diffuser": m.diffuser(),
    }
    for i,(x,y) in enumerate(m.VOL_EARS):
        end = m.DEPTH-m.BODY_L-m.INSULATOR_L-m.TAB_L
        parts[f"Switch tab {i+1}"] = b(m.BX+(-1)**i*m.TAB_PITCH/2,m.CY,.5,1.9,end,m.TAB_L)
        parts[f"Volbox retaining washer {i+1}"] = m.ring(x,y,6,1.65,m.VOL_REAR-1,1)
        parts[f"Audio plug allowance {i+1}"] = d(m.VX,m.CY+(-1)**i*m.JACK_CENTERS/2,
                                                m.PLUG_D/2,m.VOL_REAR-m.PLUG_LEN,m.PLUG_LEN)
    for side,(x,y) in zip("LR",m.DRIVERS):
        z = m.JOIN-2.6
        face = b(x,y,65.31,65.6,z-5,5)
        basket = d(x,y,51.79/2,z-31.84+14.52,31.84-14.52-5)
        magnet = d(x,y,45.05/2,z-31.84,14.52)
        parts[f"Speaker {side}"] = face.fuse(basket,magnet)
    return parts


def fasteners(base,cover):
    for x,y in m.FEET:
        # An 8 mm access channel clears a 5.5 mm head, not a socket driver.
        head = m.disk(x,y,2.75,0,m.POST_Z-5)
        screw = m.disk(x,y,1.5,m.POST_Z-5,10)
        assert base.intersect(head.fuse(screw)).Volume() < 1e-6
        assert cover.intersect(screw).Volume() < 1e-6
    for x,y in m.DRIVERS:
        for dx in (-m.SPACING/2,m.SPACING/2):
            for dy in (-m.SPACING/2,m.SPACING/2):
                shaft = m.disk(x+dx,y+dy,1.5,m.JOIN-8.4,10)
                assert cover.intersect(shaft).Volume() < 1e-6
    for x,y in m.VOL_EARS:
        assert cover.intersect(m.disk(x,y,1.5,m.VOL_REAR-1,6)).Volume()<1e-6
    print("Six housing, eight driver and two Volbox screw paths clear.")
    for s in (-1,1):
        strap = m.box(m.BRICK_X+s*15,m.BRICK_Y,4.8,45,m.FLOOR+.3,1.5)
        assert base.intersect(strap).Volume()<1e-6
    print("Power strap paths clear for 4.8 x 1.5 mm section.")
    assert m.BUTTON_HOLE>m.BUTTON_BARREL and m.KNOB_HOLE>m.KNOB_D
    # Test a 21 mm OD tool and an extra 20 mm for the two leads.
    tool = m.disk(m.BX,m.CY,10.5,0,m.JOIN)
    assert cover.intersect(tool).Volume()<1e-6
    end=m.DEPTH-m.BODY_L-m.INSULATOR_L-m.TAB_L
    assert base.intersect(m.box(m.BX,m.CY,12,10,end-20,20)).Volume()<1e-6
    print(f"Button: {m.BUTTON_HOLE} mm through-hole, nut/tool access clear; terminals end {m.JOIN-end:.1f} mm behind inner face.")
    assert m.VOL_REAR + m.VOL_TOTAL > m.DEPTH
    print(f"Knob projects {m.VOL_REAR+m.VOL_TOTAL-m.DEPTH:.2f} mm. Rear clearance: {m.VOL_REAR-m.FLOOR:.2f} mm.")


def check_diffuser(cover):
    disc = m.diffuser()
    check_mesh("Diffuser",disc)
    assert 0 < m.DIFF_R < m.LIGHT_BORE_R
    # Sweep the disk in from the open rear before the LED board is installed.
    path = m.disk(0,m.LY,m.DIFF_R,m.FLOOR,m.JOIN-m.FLOOR)
    assert cover.intersect(path).Volume() < 1e-6
    # The logo tools extend past both sides of the stencil. Test their full
    # contours, not just vertices, with a 2 mm margin to the disk edge.
    area = m.disk(0,m.LY,m.DIFF_R-2,m.JOIN-2,m.FACE+4)
    assert all(tool.cut(area).Volume()<1e-6 for tool in m.logo())
    gap = disc.BoundingBox().zmin-m.LED_FACE
    assert abs(gap-m.AIR)<1e-6
    print(f"Diffuser loads through the rear; >= 2 mm logo overlap, {gap:g} mm nominal light gap.")


def verify():
    shapes = cq.importers.importStep(str(m.HERE/"SoundMask.step")).solids().vals()
    assert len(shapes)==2 and all(s.isValid() for s in shapes)
    base,cover = sorted(shapes,key=lambda s:s.BoundingBox().zmin)
    print("STEP: two valid solids.")
    check_mesh("Base",base)
    check_mesh("Cover",cover)
    check_diffuser(cover)
    assert base.intersect(cover).Volume()<1e-6
    print("Cover/base interference: 0 mm3.")
    hardware = envelopes()
    for (a,x),(b,y) in combinations({**hardware,"Base":base,"Cover":cover}.items(),2):
        if a=="Base" or not overlaps(x.BoundingBox(),y.BoundingBox()):
            continue
        overlap = x.intersect(y).Volume()
        assert overlap < 1e-5, (a,b,overlap)
    for name,part in hardware.items():
        bb = part.BoundingBox()
        print(f"Clear: {name} ({bb.xlen:g} x {bb.ylen:g} x {bb.zlen:g})")
    fasteners(base,cover)
    print("Nominal solid envelopes only. Check real connectors, fasteners, wiring, print fit and temperatures.")


def overlaps(a,b):
    return all(getattr(a,k+'min')<getattr(b,k+'max')-1e-7 and
               getattr(a,k+'max')>getattr(b,k+'min')+1e-7 for k in 'xyz')


if __name__=="__main__":
    verify()
