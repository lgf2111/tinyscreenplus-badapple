// Bad Apple case for TinyScreen+ (see ../CASE_FACTS.md for where every number comes from).
// Axes: x = left/right, y = up (stem), z = toward the screen. Units mm.
// Export one part at a time, already in print orientation:
//   openscad --backend=Manifold -D 'part="front"' -o front.stl apple_case.scad
// part = "front" | "lid" | "plunger" (print 4) | "slider" | "fittest" | "assembly" | "section"
part = "assembly";

// ---------- apple shape (DESIGN) ----------
PTS = [[0,-23],[.15,-24.2],[.3,-24.9],[.5,-23.8],[.7,-20.5],[.88,-14],[.98,-6],[1,0],
       [.98,8],[.9,14],[.75,19.5],[.5,23.2],[.3,23.8],[.15,22.2],[0,18.5]];
K  = 1.1;    // outline scale (1 = the 54 mm wide drawing)
P  = 5;      // cross-section squareness (2 = ellipse)
Q  = 0.25;   // how slowly the depth falls off toward top and bottom
HF = 16;     // front half-depth at the widest point
HB = 19;     // back half-depth before the flat back is cut
ZF = 13;     // z of the OLED glass front
BY = 0.7;    // y of the board centre

// ---------- hardware with leeway (MEASURED/ESTIMATE + clearance) ----------
CL    = 0.6;            // clearance per side around the board
BW    = 27 + 2*CL;      // board pocket width  (board ~27)
BH    = 26 + 2*CL;      // board pocket height (board ~24.5-26)
STACK = 18;             // stack depth allowance (measured 14-15 + BLE bump 2-3)
ZS    = ZF - STACK;     // split plane between front and lid
ZB    = ZS - 9;         // lid inner back: battery 5 + foam
WALL  = 1.6;
ZBACK = ZB - WALL;      // flat back face of the lid (its print bed face)
BTN_Z = ZF - 2.8;       // side buttons and slide switch depth
BTNS  = [BY - 7.6, BY - 0.4];  // button y (about 5 and 12.5 mm from the USB end)
SL    = BY + 8.9;       // slide switch y (about 20 mm from the USB end)
WIN   = [22, 16.6];     // screen window, covers both screen-position estimates
WIN_Y = BY + 2.7;

// ---------- mechanisms (DESIGN) ----------
G     = 0.3;     // sliding clearance per side
PT    = 3;       // plunger thickness (y)
FIN_T = 0.9;     // flexing finger thickness
FIN_L = 10;      // finger length
U_IN  = BW/2;    // pocket side wall, |x|
U_OUT = 20.6;    // outer edge of the plunger channel, |x|
BUMP_TOP = BTN_Z + 1.5;
RAMP_C   = 16.8 + BUMP_TOP + 0.2;   // ramp face: |x| + z = RAMP_C (0.2 gap at rest)
FIN_BASE = BUMP_TOP - FIN_L;
EAR_Z    = ZB + 1;                   // plunger ears rest on this lid step
PROUD    = 1.8;                      // knob stand-off behind the back = full travel
SL_TRAV  = 1.9;                      // slider travel each way

$fn = 40;
N = 120; M = 96;

// ---------- apple solid ----------
function cr(p0,p1,p2,p3,t) = let(v0=(p2-p0)*.5, v1=(p3-p1)*.5)
    (2*p1-2*p2+v0+v1)*t*t*t + (-3*p1+3*p2-2*v0-v1)*t*t + v0*t + p1;
P27 = [for (p = PTS) [p[0]*27, p[1]]];
function gp(i) = P27[max(0, min(len(P27)-1, i))];
PROF = [for (i = [0:N]) let(t = i/N*(len(P27)-1), k = min(floor(t), len(P27)-2), w = t-k,
         q = cr(gp(k-1), gp(k), gp(k+1), gp(k+2), w)) [max(0, q[0])*K, q[1]*K]];

function ring_pt(a, y, th) = let(c = cos(th), s = sin(th),
    rho = 1/pow(pow(abs(c),P) + pow(abs(s),P), 1/P),
    b = (s >= 0 ? HF : HB) * pow(a/(27*K), Q))
    [a*rho*c, y, b*rho*s];

// A lathe hides the top dip behind its rim, so the front outline is also cut straight through.
module apple() intersection() {
    linear_extrude(80, center = true)
        polygon(concat(PROF, [for (i = [N-1:-1:1]) [-PROF[i][0], PROF[i][1]]]));
    apple_lathe();
}
module apple_lathe() {
    pts =concat([[0, PROF[0][1], 0], [0, PROF[N][1], 0]],
        [for (i = [1:N-1], j = [0:M-1]) ring_pt(PROF[i][0], PROF[i][1], j*360/M)]);
    function id(i, j) = 2 + (i-1)*M + (j % M);
    faces = concat(
        [for (j = [0:M-1]) [0, id(1, j+1), id(1, j)]],
        [for (j = [0:M-1]) [1, id(N-1, j), id(N-1, j+1)]],
        [for (i = [1:N-2], j = [0:M-1]) [id(i, j), id(i, j+1), id(i+1, j+1), id(i+1, j)]]);
    polyhedron(pts, faces, convexity = 6);
}

module stem() {   // centred just above the split so its flat underside prints on the bed
    intersection() {
        translate([1.6*K, 18.0*K, ZS + 1.9]) rotate([0, 0, -12]) rotate([-90, 0, 0])
            cylinder(r1 = 2.6, r2 = 1.8, h = 10.5);
        box([-60, 60], [-60, 60], [ZS, 40]);
    }
}

// ---------- helpers ----------
module box(x, y, z) translate([x[0], y[0], z[0]]) cube([x[1]-x[0], y[1]-y[0], z[1]-z[0]]);
// 2D profile in (u = outward |x|, z), extruded over y [y0, y1], mirrored to the left for s = -1
module side_prof(s, y0, y1) mirror([s < 0 ? 1 : 0, 0, 0])
    translate([0, y1, 0]) rotate([90, 0, 0]) linear_extrude(y1 - y0) children();
// 2D profile in (v = outward distance from y0, z), extruded over x [-w/2, w/2]; d = outward y sign
module end_prof(y0, d, w) multmatrix([[0, 0, 1, -w/2], [d, 0, 0, y0], [0, 1, 0, 0]])
    linear_extrude(w) children();

// ---------- snap hooks: on the lid, catch outward, 45 degree faces both ways so it pries off ----------
HOOK_W = 6; HOOK_T = 1.2; HOOK_TIP = ZS + 8; CATCH = 0.45;
HOOK_ROOT = ZS - 4;                       // free length 12 mm -> about 0.6 % strain at full catch
HOOK_ZC = HOOK_TIP - 3;                    // bottom of the catch
HOOKS = [[BY - 17.4, -1], [BY + 15.6, 1]]; // [outer face y, outward direction]
module catch_prof(e = 0) offset(delta = e) polygon([[-0.5, HOOK_ZC - 0.5], [0, HOOK_ZC], [CATCH, HOOK_ZC + CATCH],
    [CATCH, HOOK_ZC + CATCH + 0.6], [0, HOOK_ZC + 2*CATCH + 0.6], [-0.5, HOOK_ZC + 2*CATCH + 1.1]]);
module hook(h) end_prof(h[0], h[1], HOOK_W) {
    translate([-HOOK_T, HOOK_ROOT - 0.6]) square([HOOK_T, HOOK_TIP - HOOK_ROOT + 0.6]);
    catch_prof();
}
module hook_slot(h) end_prof(h[0], h[1], HOOK_W + 0.8) {
    translate([-HOOK_T - CATCH - 0.4, ZS - 1]) square([HOOK_T + CATCH + 0.6, HOOK_TIP - ZS + 1.4]);
    catch_prof(0.25);
}
module hook_relief(h) end_prof(h[0], h[1], HOOK_W + 1) translate([-HOOK_T - 0.7, HOOK_ROOT]) square([HOOK_T + 1.4, 10]);

// ---------- cavities ----------
module front_cavities() {
    box([-BW/2, BW/2], [BY - BH/2, BY + BH/2], [ZS - 1, ZF]);                 // board pocket
    box([-11.8, -6.2], [BY - 16.4, BY - 12], [ZS - 1, ZF - 4]);                // JST plug
    hull() {                                                                   // screen window, flared
        translate([0, WIN_Y, ZF - 0.1]) linear_extrude(0.1) offset(1) square(WIN - [2, 2], center = true);
        translate([0, WIN_Y, ZF + 6]) linear_extrude(0.1) offset(1 + 6*tan(35)) square(WIN - [2, 2], center = true);
    }
    for (s = [-1, 1], b = BTNS) side_prof(s, b - PT/2 - G, b + PT/2 + G)       // plunger + finger chamber, 45 deg ramp
        polygon([[U_IN, ZS - 1], [U_OUT, ZS - 1], [U_OUT, RAMP_C - U_OUT],
                 [14.8, RAMP_C - 14.8], [U_IN - 0.5, RAMP_C - 14.8]]);
    box([13.6, 16.2], [SL - 2.5 - SL_TRAV - G, SL + 2.5 + SL_TRAV + G], [ZS - 1, ZF - 0.9]);   // slider arm
    for (h = HOOKS) hook_slot(h);
    box([-5, 5], [PROF[0][1] - 4, PROF[0][1] + 2.5], [ZS - 1, ZS + 1.4]);      // pry notch at the bottom
}

module lid_cavities() {
    box([-13, 8.5], [BY - 13.5, BY + 7.5], [ZB, ZS + 1]);                      // battery + foam
    for (s = [-1, 1], b = BTNS) side_prof(s, b - PT/2 - G, b + PT/2 + G) {      // plunger bore + ear room
        polygon([[15.3 - G, ZBACK - 1], [20.3 + G, ZBACK - 1], [20.3 + G, ZS + 1], [15.3 - G, ZS + 1]]);
        polygon([[13.0, EAR_Z], [20.3 + G, EAR_Z], [20.3 + G, ZS + 1], [13.0, ZS + 1]]);
    }
    box([13.4, 18.9], [SL - 4 - SL_TRAV - G, SL + 4 + SL_TRAV + G], [ZB, ZS + 1]);   // slider body channel
    box([13.5, 17.7], [SL - 1.5 - SL_TRAV - G, SL + 1.5 + SL_TRAV + G], [ZBACK - 1, ZB + 0.1]);  // knob slot
    for (h = HOOKS) hook_relief(h);
}

// ---------- parts (in assembled position) ----------
module front() difference() {
    union() { intersection() { apple(); box([-60, 60], [-60, 60], [ZS, 40]); } stem(); }
    front_cavities();
}
module lid() union() {
    difference() {
        intersection() { apple(); box([-60, 60], [-60, 60], [ZBACK, ZS]); }
        lid_cavities();
    }
    for (h = HOOKS) hook(h);
}

// Plunger at rest. All four are the same part: flip it over for the left side.
module plunger_prof() {
    polygon([[15.3, ZBACK - PROUD], [20.3, ZBACK - PROUD], [20.3, FIN_BASE], [15.3, FIN_BASE]]);  // rod + knob
    translate([13.3, EAR_Z]) square([2.1, 1.6]);                                                  // ear
    translate([15.3, FIN_BASE - 0.1]) square([FIN_T, FIN_L + 0.1]);                               // finger
    translate([14.4, BTN_Z - 1]) square([1.0, 2]);                                                // nub on the button
    polygon([[15.3 + FIN_T - 0.1, BUMP_TOP - 1.6], [16.8, BUMP_TOP - 0.9], [16.8, BUMP_TOP],      // cam bump
             [15.3 + FIN_T - 0.1, BUMP_TOP]]);
}
module plunger(s = 1, b = BTNS[0]) side_prof(s, b - PT/2, b + PT/2) plunger_prof();

module slider() {   // centred position; body in the lid, knob out the back, fork on the switch lever
    box([13.8, 18.5], [SL - 4, SL + 4], [ZB + 0.3, ZS - 0.3]);             // body
    box([13.8, 17.4], [SL - 1.5, SL + 1.5], [ZBACK - PROUD, ZB + 0.4]);     // knob
    difference() {                                                         // arm with fork
        box([13.8, 15.8], [SL - 2.5, SL + 2.5], [ZS - 0.4, ZF - 1.3]);
        box([13, 17], [SL - 1.3, SL + 1.3], [BTN_Z - 1.2, ZF]);
    }
}

// ---------- output ----------
if (part == "front") translate([0, 0, -ZS]) front();                          // split face down
else if (part == "lid") translate([0, 0, -ZBACK]) lid();                      // flat back down, hooks up
else if (part == "fittest") translate([0, 0, -ZS]) intersection() {        // 3 mm ring of the front: test the board fit first
    front(); box([-60, 60], [-60, 60], [ZS, ZS + 3]);
}
else if (part == "plunger") rotate([90, 0, 0]) translate([0, -BTNS[0], 0]) plunger();   // lies flat
else if (part == "slider") translate([0, 0, -13.8]) rotate([0, -90, 0]) slider();       // lies on its inner face
else if (part == "section") intersection() {                                  // cut through the right lower button
    union() { front(); lid(); plunger(1, BTNS[0]); plunger(-1, BTNS[0]); slider(); }
    box([-40, 40], [BTNS[0] - 0.01, BTNS[0] + 0.01 + 0.5], [-30, 30]);
}
else {
    color("#2b2b2b") front();
    color("#3a3a3a") translate([0, 0, -12]) lid();
    color("#1D9E75") for (s = [-1, 1], b = BTNS) translate([0, 0, -12]) plunger(s, b);
    color("#7F77DD") translate([0, 0, -12]) slider();
}
