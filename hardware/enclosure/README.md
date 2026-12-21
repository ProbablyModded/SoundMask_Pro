# SoundMask 04 | Momentary button, front volume and removable diffuser

## Design and wiring files

The STL and STEP files are in this directory. The editable CadQuery source is
`enclosure.py`; `verify.py` checks the exported geometry. See the [fit guide](docs/SoundMask-Fit-Guide.pdf)
and [component render](docs/SoundMask-Components.png) before printing.

For wiring, start with the [color-coded three-page guide](docs/SoundMask-Color-Wiring.pdf):
[button and USB](docs/SoundMask-Color-Wiring-1.png),
[LED signal path](docs/SoundMask-Color-Wiring-2.png), and
[breadboard jumpers](docs/SoundMask-Color-Wiring-3.png). The
[signal schematic](docs/SoundMask-Wiring.pdf) is also available.
Disconnect power before wiring. Verify the actual board markings and button
contacts; LED pad positions vary. Audio and power distribution are not shown.
The [light box view](docs/SoundMask-Lightbox.png) illustrates the diffuser.

Start with the fit guide. The assembled model is 218 x 218 x 76 mm, not
including hardware. The STLs have millimetre coordinates. Use 100% scale.

- SoundMask-Base.stl: wall face on the bed, chambers open upward.
- SoundMask-Cover.stl: logo face on the bed. Mirrored lettering seen from
  above is the inside of the stencil. Do not mirror it in the slicer.
- SoundMask-Diffuser.stl: separate 129.2 x 1.6 mm disk. Print flat in
  translucent white PETG or cut the same disk from translucent sheet.
- SoundMask.step: open in FreeCAD as two assembled shell solids. The front of
  the assembled model points toward +Z. The top edge is at +Y.
- SoundMask-Render.png: assembled front with controls. Lighting is simulated.
- SoundMask-Components.png: view with the front panel and light box hidden.
  The speakers and controls actually attach to the cover. Hardware is
  illustrative, based on measured sizes, with wiring omitted.
- SoundMask-Base-Loaded.png: what remains when the front is removed.
- SoundMask-Lightbox.png: cross-section and optical stack.
- SoundMask-Interior.png: both unloaded shell parts in print orientation.
- SoundMask-Fit-Guide.pdf: component layout, front controls and assembly.
- SoundMask-Wiring.pdf / .png: Pi soft shutdown and wake, ESP32-C3 USB
  serial and WS2812B data path. Distribution and audio are not included.

## Before printing

The power bay is 84 x 70 x 32 mm above the strap supports. The measured
charger and receptacle together were approximately 68.61 x 41.95 x 22.61.
Leave additional room for cable bends, plugs, tie heads and tolerance.
Test the actual assembly. The CAD check does not model connector geometry.

The momentary button goes through a 12.4 mm opening in the 4 mm cover.
The 12 mm barrel, not the 9 mm actuator, determines the hole. Fit the
seal outside, then the nut behind the cover. Its profile is 14 mm across
the flats and 15.6 mm at the widest point in the drawing. Two contacts
are on 7 mm centers. Check the actual thread length, bore fit, and switch
action. Confirm a normally open dry contact before using the GPIO diagram.
The knob passes through a separate 14.2 mm opening.
Mount the Volbox with the knob facing forward in the integral cover sleeve.
The 15.07 x 36.35 x 44.24 mm controller is assumed to have a centered
12.355 mm knob. Its 59.745 mm total length gives 11.505 mm of projection.
Check knob centering and jack location on the actual part.

Two 12 mm OD x 1 mm retaining washers with M3 x 6 screws overlap the rear
edge of the controller. There is 24.76 mm from the back of the controller
to the inside rear floor. Straight 20 mm plug bodies leave only 4.76 mm
for cable bends; test low-profile right-angle plugs. The test model assumes
17 mm jack spacing. The available volume is not a guarantee of cable fit.

There are 20 M3 insert positions (six closure screws, eight driver screws,
two Volbox retainers and four LED clips). Check the 4.35 mm bore against
your actual insert kit. Seal the driver flanges and well rims separately.

## Logo light box

With the cover face down, drop the diffuser into the 130 mm bore against
the back of the logo. Secure it around its outside edge with small removable
tabs or dots of adhesive, away from the cutouts. There is no snap lip.
The disk leaves 0.4 mm radial play. The centered disk overlaps the entire
stencil by at least 2 mm. Backlight a small material sample before printing.

Then install the 132.08 mm LED matrix, emitters toward the diffuser. The
board seats at the rear step of the 140 mm integral light box. Its four
M3 ears on 102 mm square centers take insulating clips or tabs overlapping
the rim. Check component and solder clearance. Retainers are hardware,
not part of the STLs. Allow 10 mm for wires behind the matrix. The 15.5 mm
air gap is nominal with a 3.25 mm matrix and no tape under the diffuser.

## Signal setup

The button is for OS shutdown and wake, not disconnecting supply power.
Check the wiring sheet for setup and references. The LED path matches the
existing firmware (ESP32-C3 GPIO8 via a USB data connection from the Pi).
Set the app's Lights page to 109 pixels, 115200 baud. No app, firmware or
Pi configuration is installed or modified by these files. An auxiliary
buffer is shown on the signal sheet, not mounted in the printed model.

The enclosure is a mechanical prototype. The checks do not establish physical
fit, acoustic performance, thermal limits, or suitability for enclosing mains
equipment. The cable notch is only a routing feature, not strain relief.

## Rebuild or check

Use Python with CadQuery, NumPy and SciPy. The design was built with the
installed CadQuery 2.9.0.dev0 and Python 3.13. Run from the extracted folder:

    python3 enclosure.py
    python3 verify.py

The first command replaces all three STLs and the STEP file. The second reads
them back and checks the CAD solids, component envelopes, mesh topology,
mounting and strap paths. Neither command changes the images or PDF. Keep
newlogo.svg next to enclosure.py; its path reader handles this artwork's
absolute cubic paths, not arbitrary SVGs.
