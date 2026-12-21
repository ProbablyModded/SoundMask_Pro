"""SoundMask, two-piece wall housing. Millimetres. +Y up, +Z toward listener."""
import math
import re
from pathlib import Path
import xml.etree.ElementTree as ET

import cadquery as cq
import numpy as np

HERE = Path(__file__).resolve().parent
W, DEPTH = 218.0, 76.0
R, WALL, FLOOR, FACE = 14.0, 3.0, 3.0, 4.0
JOIN = DEPTH - FACE
INNER = W / 2 - WALL
SX, SY = 64.25, -66.4
DRIVERS = ((-SX, SY), (SX, SY))
SPACING = 51.0
GASKET = 0.8
WELL, WELL_WALL = 72.0, 2.3
LY, BOX_R, ART_W = 34.5, 70, 124
LIGHT_BORE_R, DIFF_R = 65.0, 64.6
MATRIX_OD, MATRIX_T, DIFF_T, AIR = 132.08, 3.25, 1.6, 15.5
LED_FACE = JOIN - DIFF_T - AIR
LED_BACK = LED_FACE - MATRIX_T
BUTTON_BARREL, BUTTON_HOLE, BUTTON_CAP = 12.0, 12.4, 9.0
NUT_OD, NUT_FLATS = 15.6, 14.0
BODY_L, INSULATOR_L, TAB_L, TAB_PITCH = 14.8, 1.3, 3.5, 7.0
BX, VX, CY = -12.4, 12.4, -65
VOL_W, VOL_H, VOL_DEPTH = 15.07, 36.35, 44.24
VOL_REAR = JOIN - VOL_DEPTH
# Offset the lower retainer to clear the adjacent rear fastening column.
VOL_EARS = ((VX-3.5,CY-22.5),(VX,CY+22.5))
KNOB_D, KNOB_HOLE, VOL_TOTAL = 12.355, 14.2, 59.745
JACK_CENTERS, PLUG_D, PLUG_LEN = 17, 10, 20  # illustrative, not caliper readings
INSERT_D = 4.35
FEET = [(s*x, y) for s in (-1, 1) for x,y in [(94,94), (97,-19.8), (18.6,-97)]]
POST_Z = JOIN - 10.0
BRICK_X, BRICK_Y = 28.0, 25.0
BAY_L, BAY_W, BAY_H = 84.0, 70.0, 32.0
DECK_Z = 8.0
PI_X, PI_Y = -70, -12.5  # board centerline, microSD end
PI_HOLES = [(PI_X+dx, PI_Y+dy) for dx in (-24.5,24.5) for dy in (3.5,61.5)]
KEY_X, KEY_Y = 54, 81
EXIT_Y = 8
EARS = [(sx*51, LY+sy*51) for sx in (-1,1) for sy in (-1,1)]


def box(x, y, a, b, z, h, r=0):
    shape = cq.Workplane("XY", origin=(x,y,z)).box(a,b,h,centered=(True,True,False))
    return (shape.edges("|Z").fillet(r) if r else shape).val()


def disk(x, y, r, z, h):
    return cq.Solid.makeCylinder(r, h, (x, y, z))


def ring(x, y, outer, inner, z, h):
    return disk(x,y,outer,z,h).cut(disk(x,y,inner,z-1,h+2))


def soft(shape, side, amount, bevel=False):
    sel = cq.Workplane(obj=shape).faces(side).edges()
    return (sel.chamfer(amount) if bevel else sel.fillet(amount)).val()


def logo():
    """Preserve the supplied stencil's original cubic paths and connected counters."""
    paths = []
    for node in ET.parse(HERE / "newlogo.svg").iter():
        if "d" not in node.attrib:
            continue
        commands = re.findall(r"[A-Za-z]|-?\d+(?:\.\d+)?", node.attrib["d"])
        assert commands[0] == "M" and commands[-1] == "Z"
        def point(j):
            return cq.Vector(float(commands[j]), -float(commands[j+1]), 0)
        start = p = point(1)
        edges = []
        for i in range(3, len(commands)-1, 7):
            assert commands[i] == "C"
            q = point(i+5)
            # The 7th traced bar doubles back on itself in a hairline loop.
            # Join its two external contour points instead of cutting that sliver.
            if len(paths)==6 and 9 <= (i-3)//7 <= 14:
                if (i-3)//7 == 14:
                    edges.append(cq.Edge.makeLine(p,q))
                    p = q
                continue
            edges.append(cq.Edge.makeBezier([p,point(i+1),point(i+3),q]))
            p = q
        if (p-start).Length > 1e-7:
            edges.append(cq.Edge.makeLine(p,start))
        paths.append(cq.Wire.assembleEdges(edges))
    outline = cq.Compound.makeCompound(paths)
    bb = outline.BoundingBox()
    art = outline.translate(-bb.center).scale(ART_W/bb.xlen).translate((0,LY,JOIN-1))
    assert len(art.Wires()) == 46
    for line in art.Wires():
        yield cq.Solid.extrudeLinear(line, [], (0,0,FACE+2))


def grille_xy(x, y):
    pitch = 6.55
    for j in range(-5,6):
        for i in range(-5,6):
            u, v = (i+0.5*(j%2))*pitch, j*pitch*math.sqrt(0.75)
            if math.hypot(u,v) <= 30.1:
                yield x+u,y+v


def diffuser():
    """Rear-loaded frosted disk at its nominal assembled position."""
    return disk(0,LY,DIFF_R,JOIN-DIFF_T,DIFF_T)


def export_diffuser():
    export_stl("Diffuser",diffuser().translate((0,-LY,DIFF_T-JOIN)))


def controls():
    # The box stands on its 15 x 36 end with the knob facing the listener.
    # At the open rear two large washers retain the box clear of both jacks.
    w,h = VOL_W+.93,VOL_H+.95
    body = box(VX,CY,w+4.8,h+4.8,VOL_REAR,VOL_DEPTH,3)
    tabs = [disk(x,y,3.8,VOL_REAR,VOL_DEPTH) for x,y in VOL_EARS]
    sleeve = body.fuse(*tabs).cut(box(VX,CY,w,h,VOL_REAR-1,VOL_DEPTH+2,.5))
    holes = [disk(x,y,INSERT_D/2,VOL_REAR-1,7) for x,y in VOL_EARS]
    holes += [disk(VX,CY,KNOB_HOLE/2,JOIN-1,FACE+2),
              disk(BX,CY,BUTTON_HOLE/2,JOIN-1,FACE+2)]
    return sleeve.clean(),holes


def legends():
    # Engrave the outside, keeping the bed-facing surface flat.
    z=DEPTH-.55
    y=CY+14
    glyph = ring(BX,y,3.45,2.45,z,1).cut(box(BX,y+3,3.3,4,z-1,3))
    yield glyph
    yield box(BX,y+2,1.05,4.7,z,1,.45)
    for j in range(11):
        length=1.45+.105*j
        bar=box(VX+9.2+length/2,CY,length,1,z,1,.38)
        yield bar.rotate((VX,CY,0),(VX,CY,1),220-j*26)


def build_cover():
    face = soft(box(0,0,W,W,JOIN,FACE,R), ">Z", 1.55, True)
    face = soft(face, "<Z", .45, True)
    print("Cutting original logo", flush=True)
    face = face.cut(*logo())
    assert len(face.Solids()) == 1, "Stencil left loose letter centres"
    # Leave a 2.3 mm grille with a 0.45 mm rear flare on every perforation.
    face = face.cut(*(disk(x,y,33.1,JOIN-1,FACE-2.3+1) for x,y in DRIVERS))
    straight, flares = [], []
    for x,y in DRIVERS:
        for a,b in grille_xy(x,y):
            straight.append(disk(a,b,2.5,JOIN-1,FACE+2))
            flares.append(cq.Solid.makeCone(3.05,2.5,.55,(a,b,DEPTH-2.4)))
    print("Grilles",len(straight),flush=True)
    face = face.cut(*straight).cut(*flares)
    # Continuous seat around each grille carries the flange gasket. Keep the
    # 64.4 mm surround clear; the corner pads reinforce the insert holes.
    pads, bores = [], []
    for x,y in DRIVERS:
        pads.append(box(x,y,69,69,JOIN-2.6,2.6,9).cut(disk(x,y,33.1,JOIN-3,4)))
        for dx in (-SPACING/2,SPACING/2):
            for dy in (-SPACING/2,SPACING/2):
                a,b=x+dx,y+dy
                pads.append(disk(a,b,3.6,JOIN-2.6,2.6))
                bores.append(disk(a,b,INSERT_D/2,JOIN-3.6,5.7))
    for x,y in FEET:
        pads.append(disk(x,y,5.2,POST_Z+.2,JOIN-POST_Z-.2))
        bores.append(disk(x,y,INSERT_D/2,POST_Z-.1,6.2))
    # Slip-in diffuser and back-loaded matrix. Hardware is outside the light path.
    pads.append(ring(0,LY,BOX_R,LIGHT_BORE_R,LED_FACE,JOIN-LED_FACE))
    pads.append(ring(0,LY,BOX_R,66.9,LED_BACK,MATRIX_T))
    for x,y in EARS:
        pads.append(disk(x,y,4.2,LED_BACK,JOIN-LED_BACK))
        bores.append(disk(x,y,INSERT_D/2,LED_BACK-.1,6))
    # Short registration fingers rather than a lip across the light box.
    for s in (-1,1):
        for y in (57,-61):
            pads.append(soft(box(s*(INNER-1.5),y,2.2,16,JOIN-6,6),"<Z",.7,True))
        pads.append(soft(box(s*61,INNER-1.5,16,2.2,JOIN-6,6),"<Z",.7,True))
    pads.append(soft(box(0,-INNER+1.5,16,2.2,JOIN-6,6),"<Z",.7,True))
    sleeve,holes=controls()
    pads.append(sleeve)
    bores.extend(holes)
    bores.extend(legends())
    print("Cover hardware", flush=True)
    return face.fuse(*pads).cut(*bores).clean()


def saddle(x, y, span, along_y=True, width=10.0):
    """Short printable bridge; tie feeds parallel to the long axis."""
    a,b = (width,span) if along_y else (span,width)
    rail = box(x,y,a,b,FLOOR,DECK_Z-FLOOR,1)
    w,d = (5.6,span+1) if along_y else (span+1,5.6)
    return rail.cut(box(x,y,w,d,FLOOR-.1,2.6))


def keyhole(x):
    y = KEY_Y
    # Insert the head low; lowering the housing lifts the shank into the neck.
    return disk(x,y,4.75,-1,FLOOR+2).fuse(
        box(x,y+6,4.6,12,-1,FLOOR+2),disk(x,y+12,2.3,-1,FLOOR+2)).clean()


def electronics():
    mounts = []
    for x,y in PI_HOLES:
        mounts.append(ring(x,y,3.15,1.05,FLOOR,7))
    # No end stops at either connector end. Open rail tunnels take two straps.
    for s in (-1,1):
        mounts.append(saddle(BRICK_X+s*15, BRICK_Y, 30))
        for k in (-1,1):
            mounts.append(box(BRICK_X+s*(BAY_L/2-9),BRICK_Y+k*(BAY_W/2+1.5),
                              16,3,FLOOR,9,1.2))
    # The space between the two wells is now reserved for the front controls.
    # ESP32 on an isolated strap pad at the right of the charger.
    mounts.append(saddle(89,45,22,False,14))
    for s in (-1,1):
        mounts.append(box(89,45+s*13,15,2,FLOOR,7,.75))
        mounts.append(soft(disk(s*17,82,8,FLOOR,20),">Z",1.6))
    mounts.extend([saddle(0,82,21),saddle(89,8,16),saddle(-28,15,16),
                   saddle(-28,52,16),saddle(88,-7,15,False)])
    return mounts


# Simple solid stroke labels, not separate text shells or system-font dependent.
GLYPHS = {
    'A':'0004 0415 1525 2534 3430 0232', 'B':'0005 0525 2534 3433 3322 2202 2231 3120 2000',
    'C':'3505 0500 0030','D':'0005 0525 2534 3431 3120 2000',
    'E':'3505 0500 0030 0222','I':'0535 2520 0030','L':'0500 0030',
    'O':'0005 0535 3530 3000','P':'0005 0535 3532 3202',
    'R':'0005 0535 3532 3202 1230','S':'3505 0503 0333 3330 3000',
    'U':'0500 0030 3035','V':'0510 1020 2035','W':'0500 0012 1222 2230 3035',
}


def label(word,x,y):
    bars = []
    pitch = .86
    for i,char in enumerate(word):
        for seg in GLYPHS[char].split():
            a,b,c,d = map(int,seg)
            u = x+pitch*((i-(len(word)-1)/2)*5.6+(a+c)/2-1.5)
            v = y+pitch*((b+d)/2-2.5)
            bar = box(0,0,pitch*math.hypot(c-a,d-b)+.76,.76,FLOOR-.45,.55)
            bars.append(bar.rotate((0,0,0),(0,0,1),math.degrees(math.atan2(d-b,c-a))).translate((u,v,0)))
    return bars[0].fuse(*bars[1:]).clean()


def build_base():
    shell = soft(box(0,0,W,W,0,JOIN,R),"<Z",2.4)
    shell = soft(shell,">Z",.45,True).cut(box(0,0,2*INNER,2*INNER,FLOOR,JOIN,R-WALL))
    cuts, mounts = [], []
    for s in (-1,1):
        cuts.append(keyhole(s*KEY_X))
        # Vents pass through the entire wall. Slots bridge only 3.6 mm when printed.
        for k in range(10):
            cuts.append(box(s*(5+k*8),INNER+WALL/2,3.6,7,24,22))
    for k in range(-3,4):
        cuts.append(box(k*6,-INNER-WALL/2,3.4,7,25,22))
    # Open at the mating seam so an intact plug does not need a large hatch.
    notch = cq.Workplane(obj=box(INNER+1,EXIT_Y,10,10,JOIN-8,10)).edges("|X and <Z").fillet(3).val()
    cuts.append(notch)
    print("Base, cable exit and vents",flush=True)
    shell = shell.cut(*cuts)
    for x,y in DRIVERS:
        side = WELL+WELL_WALL*2
        well = box(x,y,side,side,FLOOR,JOIN-FLOOR-GASKET,7.5+WELL_WALL)
        well = well.cut(box(x,y,WELL,WELL,FLOOR-1,JOIN,7.5))
        well = well.cut(box(x,y+WELL/2,5,10,JOIN-GASKET-2.6,5))
        mounts.append(well)
    bores = []
    for x,y in FEET:
        mounts.append(disk(x,y,6,FLOOR,POST_Z-FLOOR))
        bores.extend([disk(x,y,4.1,-1,POST_Z-5+1),disk(x,y,1.8,POST_Z-6,7)])
    mounts.extend(electronics())
    shell = shell.fuse(*mounts).cut(*bores)
    print("Base legends",flush=True)
    words = [('PI',PI_X,23),('POWER',BRICK_X,25),
             ('LED',89,24),('CORD',0,99),('L',-SX,SY),('R',SX,SY)]
    return shell.cut(*(label(*item) for item in words)).clean()


def print_pose(cover):
    return cover.rotate((0,0,0),(0,1,0),180).translate((0,0,DEPTH))


STL = np.dtype("3<f4,(3,3)<f4,<u2")


def export_stl(name, shape):
    path = HERE/f"SoundMask-{name}.stl"
    if not shape.exportStl(str(path),tolerance=.022,angularTolerance=.14,relative=False):
        raise RuntimeError(f"Failed to export {path}")
    # OCCT can emit +0 on one facet and ~-1e-14 on its neighbour.
    facets = np.memmap(path,mode="r+",dtype=STL,offset=84)
    pts = facets["f1"]
    pts[np.abs(pts)<1e-7] = 0
    facets.flush()


def build():
    shapes = {}
    asm = cq.Assembly(name="SoundMask")
    for name, fn in (("Base",build_base),("Cover",build_cover)):
        part = fn()
        print(name,"solids",len(part.Solids()),"volume",round(part.Volume()),flush=True)
        assert len(part.Solids()) == 1 and part.isValid(), name
        part = part.Solids()[0]
        shapes[name] = part
        asm.add(part, name=name, color=cq.Color(.165,.18,.21) if name=='Base' else cq.Color(.22,.235,.265))
        print_part = print_pose(part) if name == 'Cover' else part
        export_stl(name, print_part)
    print("Checking fit",flush=True)
    common = shapes['Base'].intersect(shapes['Cover']).Volume()
    assert common < 1e-5, common
    asm.export(str(HERE/"SoundMask.step"))
    export_diffuser()
    print("Two-body STEP, both shell STLs and separate diffuser exported. Intersection:",common,flush=True)


if __name__ == "__main__":
    build()
