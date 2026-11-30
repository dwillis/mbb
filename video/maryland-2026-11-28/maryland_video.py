"""Manim scenes: why Maryland is struggling, 2026-27 (through 2026-11-28).

All numbers come from the two scorecards:
  http://thescoop.org/mbb/2026-27/maryland/index.html
  http://thescoop.org/mbb/2026-27/maryland/without-alcorn-state/index.html
chart_data.json holds the per-team points read from those pages' charts.

Render one scene:   manim -qh --fps 30 maryland_video.py S2OffDef
Render everything:  ./render.sh
"""

import json
from pathlib import Path

import numpy as np
from manim import *

BG = "#10151c"
INK = "#e9edf1"
MUTED = "#8f9baa"
FAINT = "#5b6675"
RED = "#e21833"
GOLD = "#ffd200"
GOOD = "#4fc3a1"
BAD = "#ff6b6b"
BLUE = "#58c4dd"
FONT = "Avenir Next"

config.background_color = BG

DATA = json.loads((Path(__file__).parent / "chart_data.json").read_text())
SHORT = {"Southern Cal": "USC", "Michigan State": "Mich. St.", "Northwestern": "N'western"}


def T(s, size=24, color=INK, bold=False, **kw):
    return Text(s, font=FONT, font_size=size, color=color,
                weight=BOLD if bold else NORMAL, **kw)


def left_at(mob, x, y):
    mob.move_to([x, y, 0], aligned_edge=LEFT)
    return mob


def right_at(mob, x, y):
    mob.move_to([x, y, 0], aligned_edge=RIGHT)
    return mob


class Plot:
    """Linear data-to-frame mapping. y0 is the data value at the bottom edge."""

    def __init__(self, x0, x1, y0, y1, left, bottom, width, height):
        self.x0, self.x1, self.y0, self.y1 = x0, x1, y0, y1
        self.left, self.bottom, self.width, self.height = left, bottom, width, height

    def p(self, x, y):
        fx = (x - self.x0) / (self.x1 - self.x0)
        fy = (y - self.y0) / (self.y1 - self.y0)
        return np.array([self.left + fx * self.width, self.bottom + fy * self.height, 0])

    def inside(self, x, y):
        lo_y, hi_y = sorted((self.y0, self.y1))
        return self.x0 <= x <= self.x1 and lo_y <= y <= hi_y

    def frame(self, xticks, yticks, xlabel, ylabel, fmt="{:g}"):
        g = VGroup()
        g.add(Rectangle(width=self.width, height=self.height, stroke_color=FAINT,
                        stroke_width=1.5).move_to(
            [self.left + self.width / 2, self.bottom + self.height / 2, 0]))
        for x in xticks:
            a = self.p(x, self.y0)
            g.add(Line(a, a + DOWN * 0.08, stroke_color=FAINT, stroke_width=1.5))
            g.add(T(fmt.format(x), 15, MUTED).move_to(a + DOWN * 0.26))
        for y in yticks:
            a = self.p(self.x0, y)
            g.add(Line(a, a + LEFT * 0.08, stroke_color=FAINT, stroke_width=1.5))
            g.add(right_at(T(fmt.format(y), 15, MUTED), a[0] - 0.14, a[1]))
        g.add(T(xlabel, 17, MUTED).move_to(
            [self.left + self.width / 2, self.bottom - 0.62, 0]))
        g.add(T(ylabel, 17, MUTED).rotate(PI / 2).move_to(
            [self.left - 0.85, self.bottom + self.height / 2, 0]))
        return g


class Base(Scene):
    def cue(self, t):
        """Hold until the scene clock reaches t seconds."""
        dt = t - self.renderer.time
        if dt > 1 / 30:
            self.wait(dt)

    def header(self, title, sub=None):
        h = left_at(T(title, 30, INK, bold=True), -6.7, 3.52)
        g = VGroup(h)
        if sub:
            g.add(left_at(T(sub, 18, MUTED), -6.7, 3.08))
        return g

    def source(self):
        return right_at(T("Source: thescoop.org/mbb scorecards · through Nov. 28, 2026",
                          13, FAINT), 6.9, -3.82)


# ---------------------------------------------------------------- 1. intro
class S1Intro(Base):
    def construct(self):
        title = T("Why is Maryland struggling?", 52, INK, bold=True)
        rec = T("3–5", 84, RED, bold=True)
        sub = T("2026-27 · through Nov. 28 · 8 Division I games", 22, MUTED)
        VGroup(title, rec, sub).arrange(DOWN, buff=0.45)
        self.play(Write(title), run_time=1.2)
        self.play(FadeIn(rec, shift=UP * 0.2), FadeIn(sub))
        self.cue(4.5)
        head = self.header("Maryland, game by game", "Final margin in each game")
        self.play(FadeOut(rec), FadeOut(sub), ReplacementTransform(title, head[0]),
                  FadeIn(head[1]), FadeIn(self.source()))

        games = [("Bucknell", 29), ("Georgetown", -12), ("Virginia", -4),
                 ("Alcorn St.", 60), ("Wagner", 17), ("Tennessee", -8),
                 ("San Diego St.", -4), ("Oregon", -15)]
        base_y, k = 0.55, 0.035
        xs = np.linspace(-5.6, 5.6, len(games))
        axis = Line([-6.5, base_y, 0], [6.5, base_y, 0], stroke_color=FAINT, stroke_width=2)
        bars, vals, names = VGroup(), VGroup(), VGroup()
        for x, (opp, m) in zip(xs, games):
            col = BLUE if m > 0 else RED
            h = abs(m) * k
            b = Rectangle(width=0.9, height=h, fill_color=col, fill_opacity=0.9,
                          stroke_width=0)
            b.move_to([x, base_y + (h / 2 if m > 0 else -h / 2), 0])
            bars.add(b)
            v = T(f"{m:+d}".replace("-", "−"), 20, col, bold=True)
            v.next_to(b, UP if m > 0 else DOWN, buff=0.1)
            vals.add(v)
            names.add(T(opp, 16, MUTED).move_to([x, -0.6, 0]))
        self.play(Create(axis), FadeIn(names))
        self.play(LaggedStart(*[GrowFromEdge(b, DOWN if g[1] > 0 else UP)
                                for b, g in zip(bars, games)], lag_ratio=0.12),
                  run_time=2)
        self.play(FadeIn(vals))
        self.cue(13)
        box = SurroundingRectangle(VGroup(bars[3], vals[3]), color=GOLD, buff=0.12,
                                   stroke_width=3)
        tag = T("117–57: the outlier", 18, GOLD, bold=True).next_to(box, RIGHT, buff=0.2)
        self.play(Create(box), FadeIn(tag))
        self.cue(17.5)

        # comparison table
        cols = [-1.2, 1.6, 4.9]
        hy = -1.3
        hdr = VGroup(T("All 8 games", 19, MUTED, bold=True).move_to([cols[1], hy, 0]),
                     T("Without Alcorn State", 19, GOLD, bold=True).move_to([cols[2], hy, 0]))
        rows = [("Record", "3–5", "2–5"),
                ("Scoring margin per game", "+7.9", "+0.4"),
                ("Adjusted net per 100 possessions", "+3.8", "0.0"),
                ("National rank, adjusted net", "111 of 355", "164 of 355")]
        tbl = VGroup()
        for i, (lab, a, b) in enumerate(rows):
            y = hy - 0.48 * (i + 1)
            tbl.add(VGroup(right_at(T(lab, 19, INK), cols[0] + 0.9, y),
                           T(a, 21, INK, bold=True).move_to([cols[1], y, 0]),
                           T(b, 21, GOLD, bold=True).move_to([cols[2], y, 0])))
        self.play(FadeIn(hdr), FadeIn(VGroup(*[r[0] for r in tbl])),
                  FadeIn(VGroup(*[r[1] for r in tbl])))
        self.cue(20.5)
        self.play(bars[3].animate.set_opacity(0.25), vals[3].animate.set_opacity(0.35),
                  LaggedStart(*[FadeIn(r[2], shift=LEFT * 0.2) for r in tbl],
                              lag_ratio=0.5), run_time=3)
        self.cue(33)
        self.play(*[FadeOut(m) for m in self.mobjects], run_time=0.6)


# ---------------------------------------------------------------- 2. offense / defense
class S2OffDef(Base):
    def construct(self):
        head = self.header("Offense and defense in context",
                           "Adjusted points per 100 possessions · 355 eligible Division I teams")
        pl = Plot(96, 128, 116, 96, -5.6, -2.75, 6.9, 5.3)
        frame = pl.frame([100, 105, 110, 115, 120, 125], [115, 110, 105, 100],
                         "Adjusted offense (higher is better) →",
                         "Adjusted defense (lower is better) →")
        self.add(self.source())
        self.play(FadeIn(head), FadeIn(frame))

        od = DATA["full"]["od"]
        gray, gold, labels = VGroup(), VGroup(), VGroup()
        label_these = {"Illinois": DOWN, "Southern Cal": UP, "Oregon": DOWN,
                       "Rutgers": RIGHT, "Wisconsin": LEFT}
        for name, conf, off, de in od:
            if name == "Maryland" or not pl.inside(off, de):
                continue
            if "Big Ten" in conf:
                d = Dot(pl.p(off, de), radius=0.075, color=GOLD)
                gold.add(d)
                if name in label_these:
                    labels.add(T(SHORT.get(name, name), 13, GOLD).next_to(
                        d, label_these[name], buff=0.07))
            else:
                gray.add(Dot(pl.p(off, de), radius=0.04, color=MUTED, fill_opacity=0.45))
        avg = 106.9
        cross = VGroup(
            DashedLine(pl.p(avg, 116), pl.p(avg, 96), stroke_color=FAINT, stroke_width=1.5,
                       dash_length=0.08),
            DashedLine(pl.p(96, avg), pl.p(128, avg), stroke_color=FAINT, stroke_width=1.5,
                       dash_length=0.08))
        avg_lab = right_at(T("national average", 13, MUTED), pl.p(127.7, 0)[0],
                           pl.p(0, avg)[1] - 0.15)
        self.play(FadeIn(gray, lag_ratio=0.01), run_time=1.8)
        self.play(Create(cross), FadeIn(avg_lab))
        better = T("better", 15, MUTED).move_to(pl.p(125.8, 97.6))
        arrow = Arrow(pl.p(121.5, 114.6), pl.p(124.7, 112.1), buff=0, stroke_width=3,
                      color=MUTED, max_tip_length_to_length_ratio=0.25)
        better.next_to(arrow, RIGHT, buff=0.1)
        self.play(GrowArrow(arrow), FadeIn(better))
        self.cue(9.5)
        self.play(LaggedStart(*[GrowFromCenter(d) for d in gold], lag_ratio=0.05),
                  FadeIn(labels), run_time=1.6)
        b10 = Dot(pl.p(113.1, 103.6), radius=0.11, color=GOLD, fill_opacity=0,
                  stroke_width=3)
        b10_lab = T("Big Ten average", 14, GOLD, bold=True).next_to(b10, UP, buff=0.12)
        b10_lab.add_background_rectangle(color=BG, opacity=0.8, buff=0.04).set_z_index(4)
        self.play(Create(b10), FadeIn(b10_lab))

        # legend + panel
        px = 2.1
        leg = VGroup(
            VGroup(Dot(radius=0.08, color=RED), T("Maryland", 16, INK)).arrange(RIGHT, buff=0.12),
            VGroup(Dot(radius=0.07, color=GOLD), T("Big Ten", 16, INK)).arrange(RIGHT, buff=0.12),
            VGroup(Dot(radius=0.05, color=MUTED), T("Other teams", 16, INK)).arrange(RIGHT, buff=0.12),
        ).arrange(RIGHT, buff=0.35)
        left_at(leg, px, 2.35)
        md = Dot(pl.p(109.8, 106.0), radius=0.12, color=RED).set_z_index(5)
        ring = Circle(radius=0.3, color=RED, stroke_width=3).move_to(md)
        md_lab = T("Maryland", 16, RED, bold=True).next_to(md, DOWN, buff=0.12)
        md_lab.add_background_rectangle(color=BG, opacity=0.8, buff=0.04).set_z_index(5)
        self.cue(13.5)
        self.play(GrowFromCenter(md), Create(ring), FadeIn(md_lab), FadeIn(leg))
        self.play(FadeOut(ring))

        def panel(title, tcolor, rows):
            g = VGroup(left_at(T(title, 19, tcolor, bold=True), px, 1.7))
            for i, (lab, val, nat, conf) in enumerate(rows):
                y = 1.0 - i * 1.25
                g.add(left_at(T(lab, 16, MUTED), px, y))
                g.add(left_at(T(val, 34, INK, bold=True), px, y - 0.48))
                g.add(left_at(T(nat, 16, INK), px + 1.75, y - 0.36))
                g.add(left_at(T(conf, 16, GOLD), px + 1.75, y - 0.66))
            return g

        p1 = panel("All 8 games", MUTED, [
            ("Adjusted offense · Big Ten avg 113.1", "109.8", "100th of 355", "15th of 18 in Big Ten"),
            ("Adjusted defense · Big Ten avg 103.6", "106.0", "146th of 355", "12th of 18 in Big Ten"),
            ("Adjusted net · Big Ten avg +9.5", "+3.8", "111th of 355", "16th of 18 in Big Ten")])
        p2 = panel("Without Alcorn State", GOLD, [
            ("Adjusted offense · Big Ten avg 113.1", "107.2", "170th of 355", "17th of 18 in Big Ten"),
            ("Adjusted defense · Big Ten avg 103.6", "107.2", "179th of 355", "15th of 18 in Big Ten"),
            ("Adjusted net · Big Ten avg +9.5", "0.0", "164th of 355", "17th of 18 in Big Ten")])
        self.play(FadeIn(p1))
        self.cue(20)
        ghost = Dot(pl.p(109.8, 106.0), radius=0.12, color=RED, fill_opacity=0,
                    stroke_width=2, stroke_opacity=0.6)
        new = pl.p(107.2, 107.2)
        trail = DashedLine(pl.p(109.8, 106.0), new, stroke_color=RED, stroke_width=2,
                           dash_length=0.06)
        self.add(ghost)
        self.play(md.animate.move_to(new), md_lab.animate.shift(new - md.get_center()),
                  Create(trail), FadeOut(p1), FadeIn(p2), run_time=1.8)
        self.cue(40)
        self.play(*[FadeOut(m) for m in self.mobjects], run_time=0.6)


# ---------------------------------------------------------------- 3. scorecard bars
class S3Scorecard(Base):
    def construct(self):
        head = self.header("Maryland vs. the Big Ten average",
                           "Without Alcorn State · rank among 355 eligible teams, 1 is best")
        self.add(self.source())
        self.play(FadeIn(head))
        bx, scale = -1.9, 4.5 / 62.0
        leg = VGroup(
            VGroup(Rectangle(width=0.35, height=0.16, fill_color=RED, fill_opacity=1,
                             stroke_width=0), T("Maryland", 16, INK)).arrange(RIGHT, buff=0.12),
            VGroup(Rectangle(width=0.35, height=0.16, fill_color=GOLD, fill_opacity=1,
                             stroke_width=0), T("Big Ten average", 16, INK)).arrange(RIGHT, buff=0.12),
        ).arrange(RIGHT, buff=0.4)
        left_at(leg, bx, 2.55)
        rk_h = right_at(T("National rank", 16, MUTED), 6.8, 2.55)
        self.play(FadeIn(leg), FadeIn(rk_h))

        def row(y, lab, md, b10, rank, col):
            l = right_at(T(lab, 19, INK), bx - 0.3, y)
            r1 = Rectangle(width=md * scale, height=0.17, fill_color=RED, fill_opacity=1,
                           stroke_width=0)
            left_at(r1, bx, y + 0.11)
            r2 = Rectangle(width=b10 * scale, height=0.17, fill_color=GOLD, fill_opacity=0.9,
                           stroke_width=0)
            left_at(r2, bx, y - 0.11)
            v1 = left_at(T(f"{md:.1f}%", 16, INK, bold=True), bx + md * scale + 0.1, y + 0.11)
            v2 = left_at(T(f"{b10:.1f}%", 16, GOLD), bx + b10 * scale + 0.1, y - 0.11)
            rk = right_at(T(rank, 22, col, bold=True), 6.8, y)
            return VGroup(l, r1, r2, v1, v2, rk)

        def show(r, rt=0.9):
            self.play(FadeIn(r[0]), GrowFromEdge(r[1], LEFT), GrowFromEdge(r[2], LEFT),
                      run_time=rt)
            self.play(FadeIn(r[3]), FadeIn(r[4]), FadeIn(r[5], shift=LEFT * 0.2),
                      run_time=0.5)

        s1 = left_at(T("WHAT WORKS", 16, GOOD, bold=True), -6.7, 2.0)
        good = [row(1.5, "Offensive rebound share", 42.1, 36.6, "11th", GOOD),
                row(0.9, "Free-throw rate (FTA / FGA)", 47.1, 38.8, "37th", GOOD),
                row(0.3, "Opponent turnover rate", 21.7, 18.0, "41st", GOOD)]
        self.play(FadeIn(s1))
        for r, t in zip(good, (3.0, 7.0, 10.5)):
            self.cue(t)
            show(r)
        self.cue(17.5)
        s2 = left_at(T("WHAT DOESN'T", 16, BAD, bold=True), -6.7, -0.4)
        bad = [row(-0.9, "Effective field goal %", 46.1, 56.5, "279th", BAD),
               row(-1.5, "Opponent effective FG%", 57.3, 47.1, "325th", BAD),
               row(-2.1, "Two-point %", 50.8, 58.1, "190th", MUTED),
               row(-2.7, "Opponent two-point %", 54.0, 48.2, "234th", BAD),
               row(-3.3, "Turnover rate", 19.4, 16.3, "249th", BAD)]
        self.play(FadeIn(s2))
        for r, t in zip(bad, (19.0, 26.0, 32.0, 34.5, 37.5)):
            self.cue(t)
            show(r)
        note = left_at(T("last of 18 in Big Ten", 14, BAD), bx + 57.3 * scale + 1.0, -1.39)
        self.play(FadeIn(note))
        self.cue(44)
        self.play(*[FadeOut(m) for m in self.mobjects], run_time=0.6)


# ---------------------------------------------------------------- 4. three-point distribution
class S4Threes(Base):
    def construct(self):
        head = self.header("Shooting distribution: the three-point line",
                           "Own three-point % vs. opponents' three-point %")
        pl = Plot(20, 48, 46, 22, -5.6, -2.75, 6.9, 5.3)
        frame = pl.frame([20, 25, 30, 35, 40, 45], [45, 40, 35, 30, 25],
                         "Own 3P% (higher is better) →",
                         "Opponent 3P% (lower is better) →", fmt="{:g}%")
        self.add(self.source())
        self.play(FadeIn(head), FadeIn(frame))
        diag = DashedLine(pl.p(22, 22), pl.p(46, 46), stroke_color=INK, stroke_width=2,
                          dash_length=0.1, stroke_opacity=0.7)
        dlab = T("equal accuracy", 13, MUTED).move_to(pl.p(42.6, 44.2)).rotate(
            np.arctan2(-pl.height / 24, pl.width / 28))
        gray, gold, labels = VGroup(), VGroup(), VGroup()
        dirs = {"Minnesota": UP, "Michigan State": RIGHT, "Rutgers": DOWN,
                "Illinois": LEFT, "Michigan": DOWN, "Oregon": RIGHT, "Ohio State": LEFT}
        for name, conf, om, oa, op, dm, da, dp in DATA["full"]["sh"]:
            if name == "Maryland" or not pl.inside(op, dp):
                continue
            if "Big Ten" in conf:
                d = Dot(pl.p(op, dp), radius=0.08, color=GOLD)
                gold.add(d)
                if name in dirs:
                    labels.add(T(SHORT.get(name, name), 13, GOLD).next_to(
                        d, dirs[name], buff=0.07))
            else:
                gray.add(Dot(pl.p(op, dp), radius=0.04, color=MUTED, fill_opacity=0.35))
        self.play(FadeIn(gray, lag_ratio=0.01), Create(diag), FadeIn(dlab), run_time=1.6)
        up = T("shoots better\nthan opponents", 14, MUTED, line_spacing=0.8).move_to(pl.p(44.3, 33.6))
        dn = T("opponents\nshoot better", 14, MUTED, line_spacing=0.8).move_to(pl.p(23.6, 30.5))
        self.cue(6.5)
        self.play(FadeIn(up), FadeIn(dn))
        self.cue(11)
        self.play(LaggedStart(*[GrowFromCenter(d) for d in gold], lag_ratio=0.05),
                  FadeIn(labels), run_time=1.6)
        md = Dot(pl.p(29.7, 38.6), radius=0.12, color=RED).set_z_index(5)
        md_lab = T("Maryland", 16, RED, bold=True).next_to(md, LEFT, buff=0.12)
        md_lab.add_background_rectangle(color=BG, opacity=0.8, buff=0.04).set_z_index(5)
        ring = Circle(radius=0.3, color=RED, stroke_width=3).move_to(md)
        self.cue(15)
        self.play(GrowFromCenter(md), Create(ring), FadeIn(md_lab))
        self.play(FadeOut(ring))
        self.cue(18)
        new = pl.p(25.9, 41.7)
        ghost = Dot(pl.p(29.7, 38.6), radius=0.12, color=RED, fill_opacity=0,
                    stroke_width=2, stroke_opacity=0.6)
        trail = DashedLine(pl.p(29.7, 38.6), new, stroke_color=RED, stroke_width=2,
                           dash_length=0.06)
        tag = T("without Alcorn State", 13, RED).next_to(new, DOWN, buff=0.18)
        self.add(ghost)
        self.play(md.animate.move_to(new), md_lab.animate.shift(new - md.get_center()),
                  Create(trail), run_time=1.5)
        self.play(FadeIn(tag))

        px = 2.1
        ptitle = left_at(T("Without Alcorn State", 19, GOLD, bold=True), px, 2.45)
        rows = [("Three-point % · Big Ten avg 36.7%", "25.9%", "334th of 355"),
                ("Opponent three-point % · Big Ten avg 30.4%", "41.7%", "347th of 355"),
                ("Own minus opponent · Big Ten avg +6.3", "−15.7", "354th of 355")]
        grp = []
        for i, (lab, val, nat) in enumerate(rows):
            y = 1.8 - i * 1.3
            g = VGroup(left_at(T(lab, 15, MUTED), px, y),
                       left_at(T(val, 36, INK, bold=True), px, y - 0.5),
                       left_at(T(nat, 17, BAD, bold=True), px + 1.95, y - 0.36),
                       left_at(T("18th of 18 in Big Ten", 15, GOLD), px + 1.95, y - 0.68))
            grp.append(g)
        self.play(FadeIn(ptitle))
        for g, t in zip(grp, (22.0, 26.5, 30.5)):
            self.cue(t)
            self.play(FadeIn(g, shift=UP * 0.15), run_time=0.7)
        self.cue(39)
        share = VGroup(
            left_at(T("Share of shots that are threes", 15, MUTED), px, -2.2),
            left_at(T("39.3%", 26, INK, bold=True), px, -2.65),
            left_at(T("Big Ten avg 42.9%", 16, GOLD), px + 1.45, -2.62))
        self.play(FadeIn(share))
        self.cue(46)
        self.play(*[FadeOut(m) for m in self.mobjects], run_time=0.6)


# ---------------------------------------------------------------- 5. where the points go
class S5Margin(Base):
    def construct(self):
        head = self.header("Where the points go in the five losses",
                           "Maryland points minus opponent points, by scoring source")
        self.add(self.source())
        self.play(FadeIn(head))
        zx, k = -1.6, 0.043
        comps = [("Free throws", 25), ("Two-pointers", -32), ("Three-pointers", -36),
                 ("Total margin", -43)]
        zero = Line([zx, 2.45, 0], [zx, 0.05, 0], stroke_color=FAINT, stroke_width=2)
        self.play(Create(zero))
        for i, (lab, v) in enumerate(comps):
            y = 2.15 - i * 0.6
            col = BLUE if v > 0 else RED
            if lab.startswith("Total"):
                col = INK
            b = Rectangle(width=abs(v) * k, height=0.36, fill_color=col,
                          fill_opacity=0.9, stroke_width=0)
            b.move_to([zx + v * k / 2, y, 0])
            l = right_at(T(lab, 19, INK, bold=lab.startswith("Total")), -4.6, y)
            val = T(f"{v:+d}".replace("-", "−"), 22, col, bold=True)
            val.next_to(b, RIGHT if v > 0 else LEFT, buff=0.12)
            self.cue(3.5 + i * 2.6)
            self.play(FadeIn(l), GrowFromEdge(b, LEFT if v > 0 else RIGHT), run_time=0.8)
            self.play(FadeIn(val), run_time=0.3)

        # three losses at the arc
        gx = [1.9, 4.0, 5.9]
        ty = 2.3
        th = VGroup(left_at(T("Threes made / attempted", 16, MUTED, bold=True), gx[0] - 1.1, ty + 0.45),
                    T("Maryland", 15, RED, bold=True).move_to([gx[1], ty, 0]),
                    T("Opponent", 15, INK, bold=True).move_to([gx[2], ty, 0]))
        games = [("Georgetown", "3 / 20", "15 / 30"), ("Tennessee", "3 / 27", "9 / 23"),
                 ("Oregon", "8 / 19", "8 / 12")]
        self.cue(14.5)
        self.play(FadeIn(th))
        for i, (opp, a, b) in enumerate(games):
            y = ty - 0.55 * (i + 1)
            g = VGroup(left_at(T(opp, 18, INK), gx[0] - 1.1, y),
                       T(a, 20, RED, bold=True).move_to([gx[1], y, 0]),
                       T(b, 20, INK, bold=True).move_to([gx[2], y, 0]))
            self.cue(15.5 + i * 3.2)
            self.play(FadeIn(g, shift=UP * 0.1), run_time=0.6)

        # baseline comparison
        self.cue(25.5)
        rule = Line([-6.7, -0.45, 0], [6.9, -0.45, 0], stroke_color=FAINT, stroke_width=1)
        bt = left_at(T("Three-point makes vs. what opponents' other games imply · 7 games, without Alcorn State",
                       17, MUTED, bold=True), -6.7, -0.85)
        self.play(Create(rule), FadeIn(bt))

        def strip(y, lab, actual, base, pts, col):
            mk = 0.085
            x0 = -2.4
            l = right_at(T(lab, 18, INK), x0 - 0.3, y)
            b_base = Rectangle(width=base * mk, height=0.42, stroke_color=MUTED,
                               stroke_width=2, fill_opacity=0)
            left_at(b_base, x0, y)
            b_act = Rectangle(width=actual * mk, height=0.26, fill_color=col,
                              fill_opacity=0.9, stroke_width=0)
            left_at(b_act, x0, y)
            end = x0 + max(actual, base) * mk
            t1 = left_at(T(f"{actual} made", 18, col, bold=True), end + 0.2, y + 0.14)
            t2 = left_at(T(f"{base:g} implied", 15, MUTED), end + 0.2, y - 0.17)
            t3 = left_at(T(pts, 24, col, bold=True), end + 1.95, y)
            return VGroup(l, b_base, b_act, t1, t2, t3)

        s1 = strip(-1.6, "Opponents' threes", 60, 46.0, "+42 points", BAD)
        s2 = strip(-2.55, "Maryland's threes", 42, 50.9, "−27 points", RED)
        for s, t in ((s1, 28.0), (s2, 36.5)):
            self.cue(t)
            self.play(FadeIn(s[0]), Create(s[1]), run_time=0.6)
            self.play(GrowFromEdge(s[2], LEFT), run_time=0.9)
            self.play(FadeIn(s[3]), FadeIn(s[4]), FadeIn(s[5]), run_time=0.5)
        note = left_at(T("Descriptive, not a forecast: it does not separate defense from opponent shot-making.",
                         14, FAINT), -6.7, -3.3)
        self.cue(42)
        self.play(FadeIn(note))
        self.cue(48)
        self.play(*[FadeOut(m) for m in self.mobjects], run_time=0.6)


# ---------------------------------------------------------------- 6. players
class S6Players(Base):
    def construct(self):
        head = self.header("Who is taking the threes?", "Makes and attempts by player")
        self.add(self.source())
        self.play(FadeIn(head))
        chip = left_at(T("7 games, without Alcorn State", 19, GOLD, bold=True), -6.7, 2.5)
        self.play(FadeIn(chip))
        x0, k = -3.6, 0.108
        season = [("Andre Mills", 9, 42), ("Mike McNair Jr.", 17, 40), ("DJ Wagner", 6, 23),
                  ("Bishop Boswell", 2, 14), ("Kaden House", 5, 13),
                  ("Baba Oladotun", 2, 9), ("Austin Brown", 0, 9)]
        losses = [("Andre Mills", 3, 29), ("Mike McNair Jr.", 15, 33), ("DJ Wagner", 6, 16),
                  ("Bishop Boswell", 1, 9), ("Kaden House", 5, 9),
                  ("Baba Oladotun", 0, 5), ("Austin Brown", 0, 5)]

        def colour(m, a):
            pct = m / a
            return GOOD if pct >= 0.36 else (BAD if pct < 0.27 else INK)

        def build(rows):
            out = []
            for i, (name, m, a) in enumerate(rows):
                y = 1.85 - i * 0.6
                col = colour(m, a)
                att = Rectangle(width=a * k, height=0.36, stroke_color=MUTED,
                                stroke_width=1.5, fill_color=MUTED, fill_opacity=0.15)
                left_at(att, x0, y)
                made = Rectangle(width=max(m * k, 0.001), height=0.36, fill_color=col,
                                 fill_opacity=0.95, stroke_width=0)
                left_at(made, x0, y)
                txt = left_at(T(f"{m} of {a}", 18, INK, bold=True), x0 + a * k + 0.15, y)
                pct = left_at(T(f"{100 * m / a:.1f}%", 18, col, bold=True),
                              x0 + a * k + 1.25, y)
                out.append(VGroup(att, made, txt, pct))
            return out

        names = VGroup(*[right_at(T(n, 19, INK), x0 - 0.25, 1.85 - i * 0.6)
                         for i, (n, _, _) in enumerate(season)])
        key = VGroup(
            VGroup(Rectangle(width=0.35, height=0.18, fill_color=INK, fill_opacity=0.95,
                             stroke_width=0), T("made", 14, MUTED)).arrange(RIGHT, buff=0.1),
            VGroup(Rectangle(width=0.35, height=0.18, stroke_color=MUTED, stroke_width=1.5,
                             fill_color=MUTED, fill_opacity=0.15),
                   T("attempted", 14, MUTED)).arrange(RIGHT, buff=0.1)).arrange(RIGHT, buff=0.35)
        left_at(key, 0.2, 2.5)
        bars = build(season)
        self.play(FadeIn(names), FadeIn(key))
        order = [1, 0, 2, 3, 6, 4, 5]          # narration order: McNair, Mills, Wagner, Boswell, Brown, House, Oladotun
        tmap = dict(zip(order, [5.0, 9.5, 15.0, 17.5, 20.0, 22.5, 24.0]))
        for i in order:
            self.cue(tmap[i])
            b = bars[i]
            self.play(Create(b[0]), run_time=0.4)
            self.play(GrowFromEdge(b[1], LEFT), FadeIn(b[2]), FadeIn(b[3]), run_time=0.6)

        cx = 3.75
        def callout(y, big, small, col):
            return VGroup(left_at(T(big, 30, col, bold=True), cx, y),
                          left_at(T(small, 15, MUTED, line_spacing=0.8), cx, y - 0.62))
        c1 = callout(1.85, "51%", "of the team's threes are taken\nby Mills and McNair", INK)
        c2 = callout(0.2, "25 of 122", "everyone but McNair: 20.5%\nteam: 42 of 162, 25.9%", BAD)
        self.cue(26.5)
        self.play(FadeIn(c1), run_time=0.5)
        self.cue(28.0)
        self.play(FadeIn(c2), run_time=0.5)

        # losses
        self.cue(34)
        chip2 = left_at(T("The 5 losses", 19, RED, bold=True), -6.7, 2.5)
        nb = build(losses)
        c3 = callout(1.85, "3 of 29", "Mills in the five losses, on 26%\nof the team's attempts", BAD)
        c4 = callout(0.2, "15 of 79", "everyone but McNair: 19.0%\nMcNair: 15 of 33, 45.5%", BAD)
        self.play(Transform(chip, chip2),
                  *[Transform(o, n) for o, n in zip(bars, nb)],
                  FadeOut(c1), FadeOut(c2), run_time=1.5)
        self.cue(39.5)
        hl = SurroundingRectangle(VGroup(names[0], bars[0]), color=RED, buff=0.1,
                                  stroke_width=2.5)
        self.play(Create(hl), FadeIn(c3))
        self.cue(46)
        self.play(FadeIn(c4))
        wins = left_at(T("In the three wins, including Alcorn State, Mills is 9 of 17.",
                         16, MUTED), -6.7, -3.0)
        self.cue(50)
        self.play(FadeIn(wins))
        self.cue(57)
        self.play(*[FadeOut(m) for m in self.mobjects], run_time=0.6)


# ---------------------------------------------------------------- 7. summary
class S7Summary(Base):
    def construct(self):
        title = left_at(T("The short version", 40, INK, bold=True), -6.2, 2.8)
        self.add(self.source())
        self.play(FadeIn(title))
        items = [
            (GOOD, "Extra chances are there.",
             "11th in offensive rebounding, 37th in free-throw rate, 41st in forcing turnovers."),
            (BAD, "The shots are not going in.",
             "25.9% from three: 334th of 355, last in the Big Ten."),
            (BAD, "Opponents' shots are.",
             "41.7% from three: 347th. Opponent effective FG% 57.3%: 325th. Both last in the Big Ten."),
            (GOLD, "Net result: an average team in a strong league.",
             "Adjusted net 0.0 without Alcorn State. Big Ten average: +9.5."),
        ]
        for i, (col, big, small) in enumerate(items):
            y = 1.55 - i * 1.3
            bar = Rectangle(width=0.1, height=0.85, fill_color=col, fill_opacity=1,
                            stroke_width=0).move_to([-6.1, y - 0.15, 0])
            g = VGroup(bar, left_at(T(big, 27, INK, bold=True), -5.8, y + 0.08),
                       left_at(T(small, 18, MUTED), -5.8, y - 0.42))
            self.cue(1.5 + i * 5.0)
            self.play(FadeIn(g, shift=RIGHT * 0.2), run_time=0.7)
        self.cue(25)
        self.play(*[FadeOut(m) for m in self.mobjects], run_time=0.8)
