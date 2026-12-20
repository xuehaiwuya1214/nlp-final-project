"""Vector marks for the paper. Coordinates use a 900-unit text column."""
from html import escape
from math import sin, cos, radians, atan2
from pathlib import Path

FIG = Path(__file__).resolve().parent / "figures"
INK, MUTED, LINE = "#17364A", "#445D6C", "#B4C8CC"
TEAL, GREEN, JADE = "#006B65", "#D9EEEA", "#48988D"
RUST, SAND, GOLD = "#9E501C", "#FAEDD7", "#D99542"
BLUE, SKY, PLUM = "#285F92", "#E4EFF8", "#76517E"
PALE, GRAY = "#F0F5F6", "#73868B"


class Art:
    def __init__(self, h, name, w=900):
        self.w, self.h = w, h
        self.s = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" width="{w}" height="{h}">',
                  f"<title>{escape(name)}</title>", '<rect width="100%" height="100%" fill="white"/>']

    def path(self, d, color=INK, sw=2, fill="none", dash=""):
        dash = f' stroke-dasharray="{dash}"' if dash else ""
        self.s.append(f'<path d="{d}" stroke="{color}" stroke-width="{sw}" stroke-linecap="round" '
                      f'stroke-linejoin="round" fill="{fill}"{dash}/>')

    def group(self, x=0, y=0, z=1):
        self.s.append(f'<g transform="translate({x} {y}) scale({z})">')

    def end(self):
        self.s.append("</g>")

    def dot(self, x, y, r, fill, edge="none", sw=1.8):
        self.s.append(f'<circle cx="{x}" cy="{y}" r="{r}" fill="{fill}" stroke="{edge}" stroke-width="{sw}"/>')

    def rect(self, x, y, w, h, fill, edge="none", sw=1, r=0):
        self.s.append(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{r}" '
                      f'fill="{fill}" stroke="{edge}" stroke-width="{sw}"/>')

    def text(self, x, y, s, size=18, color=INK, *, bold=False, align="start", latin=False):
        family = "Arial" if latin else "Microsoft YaHei"
        self.s.append(f'<text x="{x}" y="{y}" font-family="{family}" fill="{color}" font-size="{size}" '
                      f'font-weight="{700 if bold else 400}" text-anchor="{align}">{escape(str(s))}</text>')

    def center(self, x, y, s, size=18, color=INK, **options):
        self.text(x, y, s, size, color, align="middle", **options)

    def line(self, x, y, x2, y2, color=INK, width=1.8, dash=""):
        self.path(f"M{x},{y} L{x2},{y2}", color, width, dash=dash)

    def head(self, x, y, theta, color, size=9):
        a = radians(theta)
        points = [(x - size*cos(a) + side * .55 * size * sin(a),
                   y - size*sin(a) - side * .55 * size * cos(a)) for side in (1, -1)]
        self.path(f"M{x} {y} L{points[0][0]} {points[0][1]} L{points[1][0]} {points[1][1]}Z", color, 1, color)

    def arrow(self, x, y, x2, y2, color=TEAL, width=2.5, dash="", size=9):
        self.line(x, y, x2, y2, color, width, dash)
        self.head(x2, y2, atan2(y2-y, x2-x)*180/3.14159265, color, size)

    def save(self, key):
        FIG.mkdir(exist_ok=True)
        (FIG/(key+".svg")).write_text("\n".join(self.s+["</svg>"])+"\n", encoding="utf8", newline="\n")


def cameo(a, x, y, role, scale=1):
    """Original profile drawings distinguish participants even in grayscale."""
    a.group(x,y,scale)
    base, tint = {"holmes": (BLUE, SKY), "soames": (TEAL, GREEN), "watson": (RUST, SAND),
                  "bannister": (MUTED, PALE)}[role]
    a.dot(0, 0, 35, tint)
    a.path("M-29 19 Q-19 14 -13 13 L-12 3 C-19 -5 -15 -18 -9 -22 Q1 -29 12 -17 L14 -9 "
           "L18 -3 14 -2 Q14 7 10 8 L5 8 6 13 Q18 17 24 23 A34 34 0 0 1 -29 19Z", base, 1.6, base)
    a.path("M-12 10 L0 18 6 13 14 17 5 31 -5 20 Z", "none", 0, "white")
    a.path("M-5 17 L2 19 7 18 4 22 8 31 4 33 0 24 -6 21 Z", base, .8, base)
    a.path("M-17 14 L-13 20 -17 22 -6 31 M12 16 L16 22 13 23 12 30", tint, 1.1)
    if role == "holmes":
        a.path("M-22 -12 Q-17 -27 -2 -27 Q8 -26 15 -18 L26 -14 Q22 -10 13 -12 Q1 -16 -23 -9Z", base, 1, base)
        a.path("M-11 -23 L-13 -13 M1 -26 Q6 -23 9 -16 M-22 -11 Q1 -19 14 -13", tint, 1.25)
        a.path("M13 2 Q26 9 26 -1 L24 -5 31 -4 Q32 13 13 3", base, 1, base)
    elif role == "soames":
        a.path("M-16 -12 Q-24 -22 -8 -26 Q7 -30 15 -16 M-16 -9 L-10 -15 -5 -22", base, 1, base)
        a.path("M-7 -7 L8 -8 M12 -6 L16 -6", "white", 1.4)
        a.dot(10,-6,4,"none","white",1.5)
        a.path("M-5 2 L5 5 14 1 Q16 13 8 16 Q-5 12 -5 2",base,1,base)
        a.path("M-3 4 L3 10 M4 7 L9 12","white",1.1)
    elif role == "watson":
        a.path("M-20 -14 C-20 -35 14 -34 14 -16 Q20 -18 24 -15 Q2 -9 -24 -11 Z",base,1,base)
        a.path("M-19 -16 Q1 -13 14 -17",tint,1.5)
        a.path("M6 -2 Q18 -3 18 4 L14 2 9 6 Q5 6 4 2Z",base,1,base)
    else:
        a.path("M-17 -13 Q-18 -26 -3 -27 Q7 -27 9 -22 Q-3 -22 -9 -15 L-10 -6Z", "white", 1, "white")
        a.path("M-7 -2 L1 3 M-3 -1 L3 3 M-6 17 L4 20 11 17 11 23 3 21 -6 23 Z",base,1.2,base)
    a.end()


def paper(a,x,y,z=1):
    a.group(x,y,z)
    for i in (12,6,0):
        a.path(f"M{i} {i} h45 l10 10 v54 h-55Z",INK,1.8,"white")
    a.path("M45 0 V10 H55 M9 13 H34 M9 21 H45 M9 29 H44 M9 37 H34 M9 45 H44 M9 53 H29",MUTED,1.65)
    a.end()


def lock(a, x, y, opened=False):
    a.group(x,y)
    a.path("M-13 -5 V-16 A13 13 0 0 1 13 -16 V-14" if opened else
           "M-13 -5 V-16 A13 13 0 0 1 13 -16 V-5", INK, 4)
    a.rect(-21,-9,42,32,SAND,RUST,2,4)
    a.dot(0,2,4,RUST)
    a.line(0,4,0,12,RUST,3)
    a.end()


def clock(a, x, y, radius, hour, minute):
    a.dot(x,y,radius,"white",INK,2)
    for i in range(12):
        u,v = sin(i*3.14159/6),-cos(i*3.14159/6)
        a.line(x+u*radius*.83,y+v*radius*.83,x+u*radius*.92,y+v*radius*.92,GRAY,1.4)
    for i,s,c in ((hour+minute/60,.48,INK),(minute/5,.73,TEAL)):
        a.line(x,y,x+s*radius*sin(i*3.14159/6),y-s*radius*cos(i*3.14159/6),c,2.4)
    a.dot(x,y,2.7,INK)


def boot(a,x,y,z=1,mirror=False):
    a.group(x,y,z)
    if mirror:
        a.s.append('<g transform="translate(150 0) scale(-1 1)">')
    a.path("M18 7 Q39 14 80 6 L75 38 Q86 58 106 68 Q119 74 138 80 Q151 86 144 98 "
           "C127 102 90 102 68 96 Q49 88 39 91 L8 92 L8 71 Q7 59 16 51 Z",INK,2.7,INK)
    a.path("M8 91 L42 90 L68 95 Q104 100 146 95 L145 102 Q103 110 67 101 Q51 95 40 96 "
           "L39 102 H7Z", INK,1.8,"#B9844C")
    a.path("M21 15 Q45 21 73 13 M14 69 Q32 58 57 86 M20 52 Q50 50 63 46 Q66 68 97 84 "
           "M61 20 L59 43 M109 74 Q93 77 92 96 M20 85 L36 84 M116 81 Q141 83 139 90", "#8AAAB4",1.8)
    a.path("M62 23 L82 20 M61 29 L81 27 M61 35 L80 33 M60 41 L82 39 M64 47 L85 44 M70 53 L89 49 "
           "M77 60 L94 54 M85 67 L100 60 M12 79 Q29 70 39 82", "white",1.35)
    a.path("M46 27 Q11 12 23 32 Q30 45 46 27 Q60 9 53 18 M46 27 Q56 40 36 48",GOLD,1.8)
    a.dot(45,26,4,SAND,GOLD,1)
    if mirror:
        a.end()
    a.end()
