"""
Quartz language
Run:  python quartz.py hello.qz
Window / image / sound ke liye PC par:  pip install pygame
Poora syntax: SYNTAX.md
"""
import os
import random as _random
import re
import sys
import time

STR_RE = re.compile(r"""('[^']*'|"[^"]*")""")
QUOTED_RE = re.compile(r"""^(['"])(.*)\1$""", re.S)


class QuartzError(Exception):
    def __init__(self, msg, line=None, file=None):
        Exception.__init__(self, msg)
        self.msg = msg
        self.line = line
        self.file = file

    def __str__(self):
        where = (self.file + " ") if self.file else ""
        if self.line:
            return "%sLine %d: %s" % (where, self.line, self.msg)
        return where + self.msg


# control-flow signals (BaseException so eval()'s "except Exception" never swallows them)
class BreakEx(BaseException):
    pass


class ContinueEx(BaseException):
    pass


class ReturnEx(BaseException):
    def __init__(self, value=None):
        BaseException.__init__(self)
        self.value = value


class ExitProgram(BaseException):
    pass


# ------------------------------------------------------------------
# Source cleaning (comments, braces)
# ------------------------------------------------------------------
def _is_apostrophe(s, i):
    """True for the ' in  What's  (between two letters) - not a quote."""
    return 0 < i < len(s) - 1 and s[i - 1].isalnum() and s[i + 1].isalnum()


def strip_comment(s):
    q = None
    for i, ch in enumerate(s):
        if q:
            if ch == q and not _is_apostrophe(s, i):
                q = None
        elif ch in "'\"":
            if not _is_apostrophe(s, i):
                q = ch
        elif ch == "#" and (i == 0 or s[i - 1].isspace()):
            # '#440046' on a Colour line is a colour, not a comment
            if re.match(r"#[0-9a-fA-F]{6}\b", s[i:]) and re.match(r"(?i)colou?r\s*:", s):
                continue
            return s[:i].rstrip()
    return s


def split_top(s):
    """Split on commas that are outside quotes and brackets."""
    parts, cur, q, depth = [], "", None, 0
    for i, ch in enumerate(s):
        if q:
            if ch == q and not _is_apostrophe(s, i):
                q = None
        elif ch in "'\"" and not _is_apostrophe(s, i):
            q = ch
        elif ch in "([":
            depth += 1
        elif ch in ")]":
            depth -= 1
        elif ch == "," and depth == 0:
            parts.append(cur)
            cur = ""
            continue
        cur += ch
    parts.append(cur)
    return parts


def clean(src):
    """-> list of (line_no, text). '}' always sits on its own entry."""
    out = []
    in_ml = False
    ml_start = 0
    for no, raw in enumerate(src.splitlines(), 1):
        s = raw.strip().lstrip("﻿")
        if s in ("/\\", "^"):                 # multi-line comment marker
            in_ml = not in_ml
            ml_start = no
            continue
        if in_ml:
            continue
        s = strip_comment(s)
        s = re.sub(r"(['\"])\.$", r"\1", s)   # Print:'text'.   <- trailing dot
        if not s:
            continue
        while s.startswith("}"):
            out.append((no, "}"))
            s = s[1:].strip()
        if s:
            out.append((no, s))
    if in_ml:
        raise QuartzError("multi-line comment (/\\) band nahi hua", ml_start)
    return out


# ------------------------------------------------------------------
# Parser
# ------------------------------------------------------------------
NAME_PAT = r"(?:'(\w+)'|\"(\w+)\"|(\w+))"
IF_RE = re.compile(r"^if\s*\((.*)\)\s*\{$", re.I)
ELIF_RE = re.compile(r"^else\s*if\s*\((.*)\)\s*\{$", re.I)
ELSE_RE = re.compile(r"^else\s*\{$", re.I)
WHILE_RE = re.compile(r"^while\s*\((.*)\)\s*\{$", re.I)
REPEAT_RE = re.compile(r"^repeat\s+(.+?)\s+times\s*\{$", re.I)
FOREACH_RE = re.compile(r"^for\s*each\s+" + NAME_PAT + r"\s+in\s+(.+?)\s*\{$", re.I)
FUNC_RE = re.compile(r"^function\s+(\w+)\s*\((.*)\)\s*\{$", re.I)
LOOP_RE = re.compile(r"^game\s+loop\s*\{$", re.I)
WIN_RE = re.compile(r"^(\w+)\.win\.com\s*\{$", re.I)
OBJ_RE = re.compile(r"^(\w+)\.(img|txt|shp)\.com\s*\{$", re.I)
LST_RE = re.compile(r"^(\w+)\.com\s*\{$", re.I)


def parse(lines):
    pos = [0]

    def body_until_close(open_no, what):
        body = []
        while True:
            if pos[0] >= len(lines):
                raise QuartzError("%s ka '}' nahi mila" % what, open_no)
            if lines[pos[0]][1] == "}":
                pos[0] += 1
                return body
            body.append(statement())

    def statement():
        no, t = lines[pos[0]]
        pos[0] += 1
        m = IF_RE.match(t)
        if m:
            branches = [(m.group(1), body_until_close(no, "If"))]
            while pos[0] < len(lines):
                no2, t2 = lines[pos[0]]
                m2 = ELIF_RE.match(t2)
                if m2:
                    pos[0] += 1
                    branches.append((m2.group(1), body_until_close(no2, "Elseif")))
                    continue
                if ELSE_RE.match(t2):
                    pos[0] += 1
                    branches.append((None, body_until_close(no2, "Else")))
                break
            return {"t": "if", "no": no, "branches": branches}
        m = WHILE_RE.match(t)
        if m:
            return {"t": "while", "no": no, "cond": m.group(1), "body": body_until_close(no, "While")}
        m = REPEAT_RE.match(t)
        if m:
            return {"t": "repeat", "no": no, "count": m.group(1), "body": body_until_close(no, "Repeat")}
        m = FOREACH_RE.match(t)
        if m:
            return {"t": "foreach", "no": no, "var": m.group(1) or m.group(2) or m.group(3),
                    "expr": m.group(4), "body": body_until_close(no, "For each")}
        m = FUNC_RE.match(t)
        if m:
            params = [p.strip() for p in m.group(2).split(",") if p.strip()]
            for p in params:
                if not re.fullmatch(r"\w+", p):
                    raise QuartzError("function ke parameter ka naam galat hai: %s" % p, no)
            return {"t": "func", "no": no, "name": m.group(1), "params": params,
                    "body": body_until_close(no, "Function " + m.group(1))}
        if LOOP_RE.match(t):
            return {"t": "gameloop", "no": no, "body": body_until_close(no, "Game loop")}
        m = WIN_RE.match(t)
        if m:
            return {"t": "win", "no": no, "name": m.group(1),
                    "body": body_until_close(no, m.group(1) + ".win.com")}
        m = OBJ_RE.match(t)
        if m:
            return {"t": "obj", "no": no, "name": m.group(1), "kind": m.group(2).lower(),
                    "body": body_until_close(no, m.group(1) + "." + m.group(2) + ".com")}
        m = LST_RE.match(t)
        if m:
            return {"t": "lst", "no": no, "name": m.group(1),
                    "body": body_until_close(no, m.group(1) + ".Com")}
        if t.endswith("{"):
            raise QuartzError("ye block samajh nahi aaya: %s" % t, no)
        return {"t": "stmt", "no": no, "text": t}

    prog = []
    while pos[0] < len(lines):
        no, t = lines[pos[0]]
        if t == "}":
            raise QuartzError("ye '}' ka koi '{' nahi hai", no)
        prog.append(statement())
    return prog


# ------------------------------------------------------------------
# Values / runtime objects
# ------------------------------------------------------------------
def _show(v):
    if v is True:
        return "True"
    if v is False:
        return "False"
    return str(v)


def infer_kind(v):
    if isinstance(v, bool):
        return "bol"
    if isinstance(v, int):
        return "num"
    if isinstance(v, float):
        return "point num"
    if isinstance(v, str):
        return "str"
    if isinstance(v, list):
        return "lt"
    return None


def _num(v):
    try:
        return int(v)
    except (ValueError, TypeError):
        raise QuartzError("%r ko num (poora number) nahi bana sakte" % (v,))


def _point(v):
    try:
        return float(v)
    except (ValueError, TypeError):
        raise QuartzError("%r ko point num (decimal) nahi bana sakte" % (v,))


def _bol(v):
    if isinstance(v, str):
        low = v.strip().lower()
        if low in ("true", "1", "yes"):
            return True
        if low in ("false", "0", "no", ""):
            return False
        raise QuartzError("%r ko bol (True/False) nahi bana sakte" % v)
    return bool(v)


def _random_fn(a, b):
    if isinstance(a, int) and isinstance(b, int):
        return _random.randint(min(a, b), max(a, b))
    return _random.uniform(a, b)


BUILTINS = {
    "len": len, "abs": abs, "min": min, "max": max, "round": round,
    "random": _random_fn, "str": _show, "num": _num, "point": _point, "bol": _bol,
}


class Obj:
    kind = "obj"

    def __init__(self, name):
        self.name = name
        self.x = 0
        self.y = 0
        self.visible = True

    def bbox(self):
        return (self.x, self.y, 0, 0)

    @property
    def width(self):
        return self.bbox()[2]

    @property
    def height(self):
        return self.bbox()[3]

    def hit(self, pos):
        x, y, w, h = self.bbox()
        return x <= pos[0] < x + w and y <= pos[1] < y + h

    def touches(self, o):
        ax, ay, aw, ah = self.bbox()
        bx, by, bw, bh = o.bbox()
        return ax < bx + bw and ax + aw > bx and ay < by + bh and ay + ah > by

    def move(self, dx, dy):
        self.x += dx
        self.y += dy

    def position(self, nx, ny):
        self.move(nx - self.x, ny - self.y)

    def draw(self, pg, screen):
        pass


class ImageObj(Obj):
    kind = "img"

    def __init__(self, surface, name):
        Obj.__init__(self, name)
        self.orig = surface
        self.surface = surface

    def bbox(self):
        return (self.x, self.y, self.surface.get_width(), self.surface.get_height())

    def draw(self, pg, screen):
        screen.blit(self.surface, (int(self.x), int(self.y)))


class TextObj(Obj):
    kind = "txt"

    def __init__(self, name, text, pg):
        Obj.__init__(self, name)
        self.pg = pg
        self.text = text
        self.size = 36
        self.color = (30, 30, 30)
        self.x, self.y = 10, 10
        self._key = None
        self._surf = None

    def surface(self):
        key = (self.text, self.size, self.color)
        if key != self._key:
            if not self.pg.font.get_init():
                self.pg.font.init()
            self._surf = self.pg.font.Font(None, max(1, int(self.size))).render(self.text, True, self.color)
            self._key = key
        return self._surf

    def bbox(self):
        s = self.surface()
        return (self.x, self.y, s.get_width(), s.get_height())

    def draw(self, pg, screen):
        screen.blit(self.surface(), (int(self.x), int(self.y)))


class ShapeObj(Obj):
    kind = "shp"

    def __init__(self, name, shape, a):
        Obj.__init__(self, name)
        self.shape = shape
        self.color = (0, 0, 0)
        self.thickness = 4 if shape == "line" else 0
        self.w = self.h = self.r = 0
        self.x2 = self.y2 = 0
        if shape == "rect":
            self.x, self.y, self.w, self.h = a
        elif shape == "circle":
            self.x, self.y, self.r = a            # x, y = centre
        else:
            self.x, self.y, self.x2, self.y2 = a  # line: start, end

    def bbox(self):
        if self.shape == "rect":
            return (self.x, self.y, self.w, self.h)
        if self.shape == "circle":
            return (self.x - self.r, self.y - self.r, 2 * self.r, 2 * self.r)
        return (min(self.x, self.x2), min(self.y, self.y2), abs(self.x2 - self.x), abs(self.y2 - self.y))

    def move(self, dx, dy):
        self.x += dx
        self.y += dy
        self.x2 += dx
        self.y2 += dy

    def draw(self, pg, screen):
        if self.shape == "rect":
            pg.draw.rect(screen, self.color, (int(self.x), int(self.y), int(self.w), int(self.h)),
                         int(self.thickness))
        elif self.shape == "circle":
            pg.draw.circle(screen, self.color, (int(self.x), int(self.y)), int(self.r), int(self.thickness))
        else:
            pg.draw.line(screen, self.color, (int(self.x), int(self.y)), (int(self.x2), int(self.y2)),
                         max(1, int(self.thickness)))


class SoundObj:
    def __init__(self, sound, name):
        self.sound = sound
        self.name = name


class Window:
    def __init__(self, name, w, h):
        self.name = name
        self.w = w
        self.h = h
        self.color = (255, 255, 255)
        self.title = None
        self.fps = 60
        self.fullscreen = False
        self.items = []          # Obj, drawn in this order


class Cursor:
    x = 0
    y = 0


class QFunc:
    def __init__(self, interp, name, params, body):
        self.interp, self.name, self.params, self.body = interp, name, params, body

    def __call__(self, *args):
        return self.interp.call_function(self, args)


# ------------------------------------------------------------------
# Interpreter
# ------------------------------------------------------------------
class Interp:
    show = staticmethod(_show)

    def __init__(self, write=print, read=input, base_dir=None):
        self.write = write
        self.read = read
        self.base_dir = base_dir or os.getcwd()
        self.vars = {}
        self.types = {}
        self.local = None         # function ke andar: local variables
        self.ltypes = None
        self.funcs = {}
        self.windows = {}
        self.last_window = None
        self.active = None
        self.handlers = []        # If (cursor.click ...) { }   -> click par
        self.loops = []           # Game loop { }               -> har frame
        self.loop_depth = 0
        self.imported = set()
        self.click_pos = None
        self.held = set()
        self.pressed = set()
        self.close_flag = False
        self.cursor = Cursor()
        self.on_frame = None      # test hook: on_frame(frame_no, screen) -> False to stop
        self._pg = None
        self._sounds = {}
        self._keycodes = {}

        R = lambda p: re.compile(p, re.I)
        N = NAME_PAT
        self.commands = [
            (R(r"^print\s*:\s*(.+)$"), self.c_print),
            (R(r"^input\s*:\s*(.+?)(?:\s+send\s+to\s+(\w+)(?:\s+as\s+(point\s+num|num|str))?)?$"), self.c_input),
            (R(r"^term\w*\.log\s*=\s*(.+)$"), self.c_print),
            (R(r"^(point\s+num|num|str|bol|lt)\s+" + N + r"\s*[=:]\s*(.+)$"), self.c_decl),
            # window
            (R(r"^add\s+window\s+" + N +
               r"\s*,\s*width\s*:\s*(\d+)\s*(?:px)?\s*,\s*length\s*:\s*(\d+)\s*(?:px)?$"), self.c_addwin),
            (R(r"^show\s+window\s+" + N + r"$"), self.c_showwin),
            (R(r"^close\s+window$"), self.c_closewin),
            (R(r"^colou?r\s*:\s*(.+)$"), self.c_colour),
            (R(r"^rename\s*:\s*(\w+)\s+to\s+(\w+)\.?$"), self.c_rename),
            (R(r"^title\s*:\s*(.+)$"), self.c_title),
            (R(r"^fps\s*:\s*(.+)$"), self.c_fps),
            (R(r"^fullscreen\s*:\s*(.+)$"), self.c_fullscreen),
            # things on the window
            (R(r"^add\s+img\s*:\s*(.+?)\s+send\s+to\s+(?:img\s+)?" + N + r"$"), self.c_addimg),
            (R(r"^add\s+sound\s*:\s*(.+?)\s+send\s+to\s+(?:sf\s+)?" + N + r"$"), self.c_addsound),
            (R(r"^add\s+text\s*:\s*(.+?)\s+send\s+to\s+(?:txt\s+)?" + N + r"$"), self.c_addtext),
            (R(r"^add\s+(rect|circle|line)\s*:\s*(.+?)\s+send\s+to\s+(?:shp\s+)?" + N + r"$"), self.c_addshape),
            (R(r"^play\s+sound\s*:\s*(.+)$"), self.c_playsound),
            (R(r"^open\s+img\s*:\s*(.+)$"), self.c_openimg),
            # inside  name.img.com / .txt.com / .shp.com
            (R(r"^position\s*:\s*(.+)$"), self.c_position),
            (R(r"^move\s*:\s*(.+)$"), self.c_move),
            (R(r"^hide$"), self.c_hide),
            (R(r"^show$"), self.c_showobj),
            (R(r"^size\s*:\s*(.+)$"), self.c_size),
            (R(r"^text\s*:\s*(.+)$"), self.c_text),
            (R(r"^change\s*:\s*(.+)$"), self.c_change),
            (R(r"^thickness\s*:\s*(.+)$"), self.c_thickness),
            (R(r"^delete$"), self.c_delete),
            # inside  name.Com  (lists)
            (R(r"^add\s*:\s*(.+?)\s+on\s+(\d+)$"), self.c_ladd),
            (R(r"^remove\s*:\s*(.+?)\s+on\s+(\d+)$"), self.c_lremove),
            (R(r"^replace\s*:\s*(.+?)\s+to\s+(.+)$"), self.c_lreplace),
            (R(r"^add\s*:\s*(.+)$"), self.c_lappend),
            (R(r"^remove\s*:\s*(.+)$"), self.c_lremoveval),
            (R(r"^clear$"), self.c_lclear),
            (R(r"^sort$"), self.c_lsort),
            (R(r"^reverse$"), self.c_lreverse),
            # program control
            (R(r"^wait\s*:\s*(.+)$"), self.c_wait),
            (R(r"^import\s*:\s*(.+)$"), self.c_import),
            (R(r"^exit$"), self.c_exit),
            (R(r"^break$"), self.c_break),
            (R(r"^continue$"), self.c_continue),
            (R(r"^return(?:\s+(.+))?$"), self.c_return),
            (R(r"^(\w+)\s*([+\-*/%])=\s*(.+)$"), self.c_aug),
            (R(r"^(\w+)\s*=\s*(.+)$"), self.c_assign),
            (R(r"^(\w+)\s*\(.*\)$"), self.c_call),
        ]

    # ---------------- variables ----------------
    def has_var(self, name):
        return (self.local is not None and name in self.local) or name in self.vars

    def lookup(self, name):
        if self.local is not None and name in self.local:
            return self.local[name]
        return self.vars.get(name)

    def kind_of(self, name):
        if self.local is not None and name in self.local:
            return self.ltypes.get(name)
        return self.types.get(name)

    def store(self, name, value, kind=None, declare=False):
        if declare:
            if self.local is not None:
                self.local[name] = value
                self.ltypes[name] = kind
            else:
                self.vars[name] = value
                self.types[name] = kind
        elif self.local is not None and name in self.local:
            self.local[name] = value
        else:
            self.vars[name] = value

    def set_object(self, name, obj):
        self.vars[name] = obj
        self.types.pop(name, None)

    # ---------------- expressions ----------------
    def prep(self, expr, cond=False):
        parts = STR_RE.split(expr)
        for i in range(0, len(parts), 2):
            p = parts[i]
            p = re.sub(r"\b(\w+)\.length\b", r"len(\1)", p, flags=re.I)
            p = re.sub(r"\b(\w+)\.index\(([^()]*)\)", r"\1[\2]", p, flags=re.I)
            p = re.sub(r"\b(\w+)\.(upper|lower)\b(?!\()",
                       lambda m: "%s.%s()" % (m.group(1), m.group(2).lower()), p, flags=re.I)
            p = re.sub(r"\bcursor\.click\s+(\w+)", r"_click(\1)", p, flags=re.I)
            p = re.sub(r"\b(\w+)\.touch\s+(\w+)", r"_touch(\1, \2)", p, flags=re.I)
            p = re.sub(r"\bkey\.hold\s+(\w+)", r"_hold('\1')", p, flags=re.I)
            p = re.sub(r"\bkey\.press\s+(\w+)", r"_press('\1')", p, flags=re.I)
            p = re.sub(r"\b(and|or|not)\b", lambda m: m.group(1).lower(), p, flags=re.I)
            p = re.sub(r"\btrue\b", "True", p, flags=re.I)
            p = re.sub(r"\bfalse\b", "False", p, flags=re.I)
            if cond:
                p = re.sub(r"(?<![<>!=])=(?!=)", "==", p)
            parts[i] = p
        return "".join(parts)

    def scope(self):
        d = dict(self.vars)
        d.update(self.funcs)
        if self.local:
            d.update(self.local)
        w = self.active or self.last_window
        d["screen_width"] = w.w if w else 0
        d["screen_height"] = w.h if w else 0
        d["cursor"] = self.cursor
        d["_click"] = self._click
        d["_touch"] = self._touch
        d["_hold"] = self._hold
        d["_press"] = self._press
        return d

    def ev(self, expr, cond=False):
        expr = expr.strip()
        try:
            return eval(self.prep(expr, cond), {"__builtins__": BUILTINS}, self.scope())
        except SyntaxError:
            m = QUOTED_RE.match(expr)
            if m and not cond:
                return m.group(2)          # 'What's your name ?'  (apostrophe inside)
            raise QuartzError("samajh nahi aaya: %s" % expr)
        except NameError as e:
            raise QuartzError("variable nahi mila: %s" % (getattr(e, "name", None) or e))
        except ZeroDivisionError:
            raise QuartzError("zero se divide nahi kar sakte")
        except IndexError:
            raise QuartzError("index list ke bahar hai: %s" % expr)
        except QuartzError:
            raise
        except RecursionError:
            raise QuartzError("function khud ko bahut zyada baar bula raha hai (recursion)")
        except Exception as e:
            raise QuartzError("expression galat hai: %s (%s)" % (expr, e))

    def item(self, tok):
        """Value for list commands: 'q' -> text, 3 -> number, name -> variable, bare word -> text."""
        tok = tok.strip()
        m = QUOTED_RE.match(tok)
        if m:
            return m.group(2)
        if re.fullmatch(r"-?\d+", tok):
            return int(tok)
        if re.fullmatch(r"-?\d+\.\d+", tok):
            return float(tok)
        if tok == "True":
            return True
        if tok == "False":
            return False
        if self.has_var(tok):
            return self.lookup(tok)
        return tok

    def check_type(self, kind, v):
        if kind == "num":
            if isinstance(v, bool) or not isinstance(v, int):
                raise QuartzError("num mein sirf poora number aa sakta hai (jaise 6). Decimal ke liye 'point num' likho")
            return v
        if kind == "point num":
            if isinstance(v, bool) or not isinstance(v, (int, float)):
                raise QuartzError("point num mein sirf number aa sakta hai (jaise 4.6)")
            return float(v)
        if kind == "str":
            if not isinstance(v, str):
                raise QuartzError("str mein sirf text aa sakta hai (jaise 'hi')")
            return v
        if kind == "bol":
            if not isinstance(v, bool):
                raise QuartzError("bol mein sirf True ya False aa sakta hai")
            return v
        if kind == "lt":
            if not isinstance(v, list):
                raise QuartzError("Lt mein list aati hai: ['a','b']")
            return v
        raise QuartzError("is variable ki value badal nahi sakte")

    def numbers(self, text, count, cmd, example):
        args = [a for a in split_top(text)]
        if len(args) != count:
            raise QuartzError("%s: %d number do (jaise %s)" % (cmd, count, example))
        out = []
        for a in args:
            v = self.ev(a)
            if isinstance(v, bool) or not isinstance(v, (int, float)):
                raise QuartzError("%s: '%s' number nahi hai" % (cmd, a.strip()))
            out.append(v)
        return out

    # ---------------- pygame helpers ----------------
    def pg(self):
        if self._pg is None:
            os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")
            try:
                import pygame
            except ImportError:
                raise QuartzError("Window/image/sound ke liye pygame chahiye. PC par terminal mein: "
                                  "pip install pygame  (Android app mein ye abhi nahi chalta)")
            self._pg = pygame
        return self._pg

    def path(self, fname):
        p = os.path.join(self.base_dir, fname)
        if not os.path.isfile(p):
            raise QuartzError("file nahi mili: %s  (ye main file wale folder mein honi chahiye: %s)"
                              % (fname, self.base_dir))
        return p

    def scale(self, surf, size):
        pg = self.pg()
        try:
            return pg.transform.smoothscale(surf, size)
        except (pg.error, ValueError):
            return pg.transform.scale(surf, size)

    def make_image(self, fname, win, name):
        pg = self.pg()
        try:
            surf = pg.image.load(self.path(fname))
        except pg.error as e:
            raise QuartzError("image khul nahi payi (%s): %s" % (fname, e))
        obj = ImageObj(surf, name)
        w, h = surf.get_size()
        if w > win.w or h > win.h:                       # window se bada ho to chhota kar do
            k = min(win.w / float(w), win.h / float(h))
            obj.surface = self.scale(surf, (max(1, int(w * k)), max(1, int(h * k))))
        obj.x = (win.w - obj.surface.get_width()) // 2    # default: window ke beech me
        obj.y = (win.h - obj.surface.get_height()) // 2
        return obj

    def load_sound(self, fname):
        pg = self.pg()
        if fname in self._sounds:
            return self._sounds[fname]
        p = self.path(fname)
        try:
            if not pg.mixer.get_init():
                pg.mixer.init()
            snd = pg.mixer.Sound(p)
        except pg.error as e:
            raise QuartzError("sound nahi chala (%s): %s. mp4 pygame nahi chalata - mp3, wav ya ogg use karo"
                              % (fname, e))
        self._sounds[fname] = snd
        return snd

    def keycode(self, name):
        key = name.lower()
        if key not in self._keycodes:
            key2 = {"enter": "return", "esc": "escape"}.get(key, key)
            try:
                self._keycodes[key] = self.pg().key.key_code(key2)
            except ValueError:
                raise QuartzError("key '%s' nahi pehchani (jaise: left, right, up, down, space, enter, esc, a, w)" % name)
        return self._keycodes[key]

    def cur_window(self):
        win = self.active or self.last_window
        if win is None:
            raise QuartzError("pehle window banao: Add window 'game', width:1080, length:1080")
        return win

    def win_for(self, ctx):
        return ctx[1] if ctx and ctx[0] == "win" else self.cur_window()

    @staticmethod
    def need_win(ctx, cmd):
        if ctx and ctx[0] == "win":
            return ctx[1]
        raise QuartzError("'%s' window block ke andar likho:  naam.win.com { ... }" % cmd)

    @staticmethod
    def need_obj(ctx, cmd, kinds=None):
        if not (ctx and ctx[0] == "obj"):
            raise QuartzError("'%s' ke liye block likho:  naam.img.com { ... }  (ya .txt.com / .shp.com)" % cmd)
        o = ctx[1]
        if kinds and o.kind not in kinds:
            names = {"img": "image", "txt": "text", "shp": "shape"}
            raise QuartzError("'%s' %s par nahi chalta" % (cmd, names[o.kind]))
        return o

    def need_list(self, ctx, cmd):
        if ctx and ctx[0] == "lst":
            return self.lookup(ctx[1])
        raise QuartzError("'%s' list block ke andar likho:  Naam.Com { ... }" % cmd)

    @staticmethod
    def nm(m, a):
        return m.group(a) or m.group(a + 1) or m.group(a + 2)

    def parse_colour(self, txt):
        txt = txt.strip()
        mm = re.fullmatch(r"#([0-9a-fA-F]{6})", txt)
        if mm:
            h = mm.group(1)
            return (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16))
        mm = re.fullmatch(r"(\d{1,3})\s*,\s*(\d{1,3})\s*,\s*(\d{1,3})", txt)
        if not mm:
            raise QuartzError("Colour aise likho:  255,255,000  ya  #440046")
        rgb = tuple(int(x) for x in mm.groups())
        if max(rgb) > 255:
            raise QuartzError("r, g, b 0 se 255 ke beech hone chahiye")
        return rgb

    # ---------------- basic commands ----------------
    def c_print(self, m, ctx):
        self.write(self.show(self.ev(m.group(1))))

    def c_input(self, m, ctx):
        prompt = str(self.ev(m.group(1)))
        if prompt and not prompt[-1].isspace():
            prompt += " "
        var = m.group(2) or "answer"
        kind = re.sub(r"\s+", " ", (m.group(3) or "str").lower())
        for _ in range(20):
            text = self.read(prompt)
            try:
                if kind == "num":
                    val = int(text.strip())
                elif kind == "point num":
                    val = float(text.strip())
                else:
                    val = text
                break
            except ValueError:
                self.write("'%s' number nahi hai, dobara likho" % text)
        else:
            raise QuartzError("sahi number nahi mila")
        self.store(var, val, kind, declare=True)

    def c_decl(self, m, ctx):
        kind = re.sub(r"\s+", " ", m.group(1).lower())
        name = self.nm(m, 2)
        raw = m.group(5).strip()
        if kind == "lt":
            try:
                v = self.ev(raw)
            except QuartzError:
                mm = re.match(r"^\[(.*)\]$", raw)
                if not mm:
                    raise
                inner = mm.group(1)
                v = [self.item(x) for x in split_top(inner)] if inner.strip() else []
        else:
            v = self.ev(raw)
        self.store(name, self.check_type(kind, v), kind, declare=True)

    def c_assign(self, m, ctx):
        name = m.group(1)
        if not self.has_var(name):
            raise QuartzError("'%s' pehle num / str / bol / point num / Lt se banao" % name)
        v = self.ev(m.group(2))
        self.store(name, self.check_type(self.kind_of(name), v))

    def c_aug(self, m, ctx):
        name, op = m.group(1), m.group(2)
        if not self.has_var(name):
            raise QuartzError("'%s' pehle num / str / bol / point num / Lt se banao" % name)
        v = self.ev("%s %s (%s)" % (name, op, m.group(3)))
        self.store(name, self.check_type(self.kind_of(name), v))

    def c_call(self, m, ctx):
        self.ev(m.group(0))

    # ---------------- windows ----------------
    def c_addwin(self, m, ctx):
        name, w, h = self.nm(m, 1), int(m.group(4)), int(m.group(5))
        if name in self.windows:
            raise QuartzError("window '%s' pehle se hai" % name)
        if not (1 <= w <= 10000 and 1 <= h <= 10000):
            raise QuartzError("window ka size 1 se 10000 px ke beech rakho")
        win = Window(name, w, h)
        self.windows[name] = win
        self.last_window = win

    def c_showwin(self, m, ctx):
        name = self.nm(m, 1)
        win = self.windows.get(name)
        if win is None:
            raise QuartzError("window '%s' nahi mili" % name)
        self.show_window(win)

    def c_closewin(self, m, ctx):
        self.close_flag = True

    def c_colour(self, m, ctx):
        rgb = self.parse_colour(m.group(1))
        if ctx and ctx[0] == "obj":
            self.need_obj(ctx, "Colour", ("txt", "shp")).color = rgb
        else:
            self.need_win(ctx, "Colour").color = rgb

    def c_rename(self, m, ctx):
        win = self.need_win(ctx, "Rename")
        old, new = m.group(1), m.group(2)
        if old != win.name:
            raise QuartzError("is block ki window ka naam '%s' hai, '%s' nahi" % (win.name, old))
        if new in self.windows and new != old:
            raise QuartzError("window '%s' pehle se hai" % new)
        del self.windows[old]
        win.name = new
        self.windows[new] = win

    def c_title(self, m, ctx):
        self.need_win(ctx, "Title").title = self.show(self.ev(m.group(1)))

    def c_fps(self, m, ctx):
        win = self.need_win(ctx, "FPS")
        v = self.ev(m.group(1))
        if isinstance(v, bool) or not isinstance(v, int) or not 1 <= v <= 240:
            raise QuartzError("FPS 1 se 240 ke beech ka poora number rakho")
        win.fps = v

    def c_fullscreen(self, m, ctx):
        win = self.need_win(ctx, "Fullscreen")
        v = self.ev(m.group(1))
        if not isinstance(v, bool):
            raise QuartzError("Fullscreen: True ya False likho")
        win.fullscreen = v

    # ---------------- things on the window ----------------
    def c_addimg(self, m, ctx):
        win = self.win_for(ctx)
        fname = m.group(1).strip().strip("'\"")
        var = self.nm(m, 2)
        obj = self.make_image(fname, win, var)
        win.items.append(obj)
        self.set_object(var, obj)

    def c_addtext(self, m, ctx):
        win = self.win_for(ctx)
        var = self.nm(m, 2)
        obj = TextObj(var, self.show(self.ev(m.group(1))), self.pg())
        win.items.append(obj)
        self.set_object(var, obj)

    def c_addshape(self, m, ctx):
        win = self.win_for(ctx)
        shape = m.group(1).lower()
        var = self.nm(m, 3)
        count = {"rect": 4, "circle": 3, "line": 4}[shape]
        example = {"rect": "x, y, width, height", "circle": "x, y, radius", "line": "x1, y1, x2, y2"}[shape]
        a = self.numbers(m.group(2), count, "Add " + shape.capitalize(), example)
        obj = ShapeObj(var, shape, a)
        win.items.append(obj)
        self.set_object(var, obj)

    def c_addsound(self, m, ctx):
        fname = m.group(1).strip().strip("'\"")
        var = self.nm(m, 2)
        self.set_object(var, SoundObj(self.load_sound(fname), var))

    def c_playsound(self, m, ctx):
        tok = m.group(1).strip().strip("'\"")
        obj = self.lookup(tok)
        snd = obj.sound if isinstance(obj, SoundObj) else self.load_sound(tok)
        snd.play()

    def c_openimg(self, m, ctx):
        win = self.cur_window()
        tok = m.group(1).strip().strip("'\"")
        obj = self.lookup(tok)
        if isinstance(obj, ImageObj):
            if obj in win.items:
                win.items.remove(obj)
        else:
            obj = self.make_image(tok, win, tok)
        obj.visible = True
        win.items.append(obj)                 # sabse upar

    # ---------------- object block commands ----------------
    def c_position(self, m, ctx):
        o = self.need_obj(ctx, "Position")
        x, y = self.numbers(m.group(1), 2, "Position", "100, 200")
        o.position(x, y)

    def c_move(self, m, ctx):
        o = self.need_obj(ctx, "Move")
        dx, dy = self.numbers(m.group(1), 2, "Move", "5, 0")
        o.move(dx, dy)

    def c_hide(self, m, ctx):
        self.need_obj(ctx, "Hide").visible = False

    def c_showobj(self, m, ctx):
        self.need_obj(ctx, "Show").visible = True

    def c_size(self, m, ctx):
        o = self.need_obj(ctx, "Size")
        if o.kind == "img":
            w, h = self.numbers(m.group(1), 2, "Size", "80, 120")
            if w < 1 or h < 1:
                raise QuartzError("Size: width aur height 1 se bade rakho")
            o.surface = self.scale(o.orig, (int(w), int(h)))
        elif o.kind == "txt":
            (n,) = self.numbers(m.group(1), 1, "Size", "40")
            if n < 1:
                raise QuartzError("Size: 1 se bada rakho")
            o.size = n
        elif o.shape == "rect":
            o.w, o.h = self.numbers(m.group(1), 2, "Size", "80, 40")
        elif o.shape == "circle":
            (o.r,) = self.numbers(m.group(1), 1, "Size", "20")
        else:
            raise QuartzError("line ka Size nahi hota, Position/Move use karo")

    def c_text(self, m, ctx):
        self.need_obj(ctx, "Text", ("txt",)).text = self.show(self.ev(m.group(1)))

    def c_change(self, m, ctx):
        o = self.need_obj(ctx, "Change", ("img",))
        new = self.make_image(m.group(1).strip().strip("'\""), self.cur_window(), o.name)
        o.orig, o.surface = new.orig, new.surface

    def c_thickness(self, m, ctx):
        o = self.need_obj(ctx, "Thickness", ("shp",))
        (n,) = self.numbers(m.group(1), 1, "Thickness", "4")
        o.thickness = max(0, n)

    def c_delete(self, m, ctx):
        o = self.need_obj(ctx, "Delete")
        for w in self.windows.values():
            if o in w.items:
                w.items.remove(o)

    # ---------------- list commands ----------------
    def c_ladd(self, m, ctx):
        L = self.need_list(ctx, "Add")
        idx = int(m.group(2))
        if not 0 <= idx <= len(L):
            raise QuartzError("Add: index %d list ke bahar hai (list mein %d cheezein hain)" % (idx, len(L)))
        L.insert(idx, self.item(m.group(1)))

    def c_lremove(self, m, ctx):
        L = self.need_list(ctx, "Remove")
        idx, val = int(m.group(2)), self.item(m.group(1))
        if idx >= len(L):
            raise QuartzError("Remove: index %d list ke bahar hai (list mein %d cheezein hain)" % (idx, len(L)))
        if L[idx] != val:
            raise QuartzError("Remove: index %d par '%s' nahi, '%s' hai" % (idx, val, L[idx]))
        L.pop(idx)

    def c_lreplace(self, m, ctx):
        L = self.need_list(ctx, "Replace")
        first, new = m.group(1).strip(), self.item(m.group(2))
        if re.fullmatch(r"\d+", first):                 # Replace: 3 to d  -> index 3
            idx = int(first)
            if idx >= len(L):
                raise QuartzError("Replace: index %d list ke bahar hai" % idx)
        else:                                           # Replace: q to d  -> item q
            val = self.item(first)
            if val not in L:
                raise QuartzError("Replace: list mein '%s' nahi mila" % val)
            idx = L.index(val)
        L[idx] = new

    def c_lappend(self, m, ctx):
        self.need_list(ctx, "Add").append(self.item(m.group(1)))

    def c_lremoveval(self, m, ctx):
        L = self.need_list(ctx, "Remove")
        val = self.item(m.group(1))
        if val not in L:
            raise QuartzError("Remove: list mein '%s' nahi mila" % val)
        L.remove(val)

    def c_lclear(self, m, ctx):
        del self.need_list(ctx, "Clear")[:]

    def c_lsort(self, m, ctx):
        try:
            self.need_list(ctx, "Sort").sort()
        except TypeError:
            raise QuartzError("Sort: list mein number aur text mix hain, sort nahi ho sakta")

    def c_lreverse(self, m, ctx):
        self.need_list(ctx, "Reverse").reverse()

    # ---------------- program control ----------------
    def c_wait(self, m, ctx):
        v = self.ev(m.group(1))
        if isinstance(v, bool) or not isinstance(v, (int, float)) or not 0 <= v <= 60:
            raise QuartzError("Wait: 0 se 60 seconds ke beech ka number likho")
        time.sleep(v)

    def c_import(self, m, ctx):
        fname = m.group(1).strip().strip("'\"")
        p = self.path(fname)
        key = os.path.abspath(p)
        if key in self.imported:
            return
        self.imported.add(key)
        try:
            with open(p, encoding="utf-8") as f:
                self.exec_block(self.load(f.read()))
        except QuartzError as e:
            if e.file is None:
                e.file = os.path.basename(p)
            raise

    def c_exit(self, m, ctx):
        raise ExitProgram()

    def c_break(self, m, ctx):
        if self.loop_depth == 0:
            raise QuartzError("Break sirf loop ke andar chalta hai")
        raise BreakEx()

    def c_continue(self, m, ctx):
        if self.loop_depth == 0:
            raise QuartzError("Continue sirf loop ke andar chalta hai")
        raise ContinueEx()

    def c_return(self, m, ctx):
        if self.local is None:
            raise QuartzError("Return sirf function ke andar chalta hai")
        raise ReturnEx(self.ev(m.group(1)) if m.group(1) else None)

    def define(self, node):
        self.funcs[node["name"]] = QFunc(self, node["name"], node["params"], node["body"])

    def call_function(self, f, args):
        if len(args) != len(f.params):
            raise QuartzError("function %s ko %d value chahiye, %d mili" % (f.name, len(f.params), len(args)))
        saved = (self.local, self.ltypes, self.loop_depth)
        self.local = dict(zip(f.params, args))
        self.ltypes = dict((p, infer_kind(a)) for p, a in zip(f.params, args))
        self.loop_depth = 0
        try:
            self.exec_block(f.body, None)
            return None
        except ReturnEx as r:
            return r.value
        finally:
            self.local, self.ltypes, self.loop_depth = saved

    # ---------------- events / window loop ----------------
    def _click(self, obj):
        if not isinstance(obj, Obj):
            raise QuartzError("cursor.click ke baad image/text/shape ka naam likho")
        return bool(self.click_pos is not None and self.active is not None
                    and obj in self.active.items and obj.visible and obj.hit(self.click_pos))

    def _touch(self, a, b):
        if not (isinstance(a, Obj) and isinstance(b, Obj)):
            raise QuartzError("touch: dono taraf image/text/shape ke naam likho")
        return bool(a.visible and b.visible and a.touches(b))

    def _hold(self, name):
        return self.keycode(name) in self.held

    def _press(self, name):
        return self.keycode(name) in self.pressed

    def show_window(self, win):
        pg = self.pg()
        pg.init()
        flags = (pg.FULLSCREEN | pg.SCALED) if win.fullscreen else 0
        screen = pg.display.set_mode((win.w, win.h), flags)
        pg.display.set_caption(win.title or win.name)
        clock = pg.time.Clock()
        self.active = win
        self.close_flag = False
        self.held = set()
        frame = 0
        try:
            while not self.close_flag:
                click = None
                self.pressed = set()
                for ev in pg.event.get():
                    if ev.type == pg.QUIT:
                        self.close_flag = True
                    elif ev.type == pg.MOUSEBUTTONDOWN and ev.button == 1:
                        click = ev.pos
                        self.cursor.x, self.cursor.y = ev.pos
                    elif ev.type == pg.MOUSEMOTION:
                        self.cursor.x, self.cursor.y = ev.pos
                    elif ev.type == pg.KEYDOWN:
                        self.held.add(ev.key)
                        self.pressed.add(ev.key)
                    elif ev.type == pg.KEYUP:
                        self.held.discard(ev.key)
                    elif ev.type == getattr(pg, "WINDOWFOCUSLOST", -1):
                        self.held = set()
                if not self.close_flag:
                    self.click_pos = click
                    try:
                        if click is not None:
                            for node in self.handlers:
                                self.exec_node(node, None)
                        for node in self.loops:
                            self.exec_block(node["body"], None)
                    finally:
                        self.click_pos = None
                screen.fill(win.color)
                for it in win.items:
                    if it.visible:
                        it.draw(pg, screen)
                pg.display.flip()
                if self.on_frame and self.on_frame(frame, screen) is False:
                    self.close_flag = True
                frame += 1
                clock.tick(win.fps)
        finally:
            self.active = None
            self.click_pos = None
            self.pressed = set()
            self.held = set()
            self.close_flag = False
            pg.display.quit()

    # ---------------- execution ----------------
    def exec_stmt(self, t, ctx):
        for pattern, fn in self.commands:
            m = pattern.match(t)
            if m:
                return fn(m, ctx)
        raise QuartzError("ye command abhi Quartz mein nahi hai: %s" % t)

    def exec_block(self, body, ctx=None):
        for node in body:
            self.exec_node(node, ctx)

    def exec_node(self, node, ctx):
        try:
            self._exec_node(node, ctx)
        except QuartzError as e:
            if e.line is None:
                e.line = node["no"]
            raise

    def _exec_node(self, node, ctx):
        t = node["t"]
        if t == "stmt":
            self.exec_stmt(node["text"], ctx)
        elif t == "if":
            for cond, body in node["branches"]:
                if cond is None or self.ev(cond, cond=True):
                    self.exec_block(body, ctx)
                    break
        elif t == "while":
            self.loop_depth += 1
            try:
                while self.ev(node["cond"], cond=True):
                    try:
                        self.exec_block(node["body"], ctx)
                    except ContinueEx:
                        continue
                    except BreakEx:
                        break
            finally:
                self.loop_depth -= 1
        elif t == "repeat":
            n = self.ev(node["count"])
            if isinstance(n, bool) or not isinstance(n, int) or n < 0:
                raise QuartzError("Repeat ke baad poora number likho (jaise 5)")
            self.loop_depth += 1
            try:
                for _ in range(n):
                    try:
                        self.exec_block(node["body"], ctx)
                    except ContinueEx:
                        continue
                    except BreakEx:
                        break
            finally:
                self.loop_depth -= 1
        elif t == "foreach":
            seq = self.ev(node["expr"])
            if not isinstance(seq, (list, str)):
                raise QuartzError("For each ke baad list (ya text) likho")
            self.loop_depth += 1
            try:
                for v in list(seq):
                    self.store(node["var"], v, infer_kind(v), declare=True)
                    try:
                        self.exec_block(node["body"], ctx)
                    except ContinueEx:
                        continue
                    except BreakEx:
                        break
            finally:
                self.loop_depth -= 1
        elif t == "func":
            self.define(node)
        elif t == "gameloop":
            raise QuartzError("Game loop sabse bahar (kisi { } ke andar nahi) likho")
        elif t == "win":
            win = self.windows.get(node["name"])
            if win is None:
                raise QuartzError("window '%s' nahi mili. Pehle likho: Add window '%s', width:1080, length:1080"
                                  % (node["name"], node["name"]))
            self.exec_block(node["body"], ("win", win))
        elif t == "obj":
            o = self.lookup(node["name"])
            want = {"img": ImageObj, "txt": TextObj, "shp": ShapeObj}[node["kind"]]
            if not isinstance(o, want):
                raise QuartzError("'%s' naam ki koi %s nahi hai (pehle Add %s likho)" % (
                    node["name"], {"img": "image", "txt": "text", "shp": "shape"}[node["kind"]],
                    {"img": "Img", "txt": "Text", "shp": "Rect/Circle/Line"}[node["kind"]]))
            self.exec_block(node["body"], ("obj", o))
        elif t == "lst":
            if not isinstance(self.lookup(node["name"]), list):
                raise QuartzError("'%s' naam ki koi list nahi hai" % node["name"])
            self.exec_block(node["body"], ("lst", node["name"]))

    def load(self, src):
        """Parse a program; register functions / click handlers / game loops; return the rest."""
        prog = []
        for n in parse(clean(src)):
            if n["t"] == "func":
                self.define(n)
            elif n["t"] == "gameloop":
                self.loops.append(n)
            elif n["t"] == "if" and any(c and re.search(r"\bcursor\.", c, re.I) for c, _ in n["branches"]):
                self.handlers.append(n)       # If (cursor.click X) { }  -> click par chalta hai
            else:
                prog.append(n)
        return prog

    def run(self, src):
        self.exec_block(self.load(src))


def run(src, write=print, read=input, base_dir=None):
    """write(text) shows output, read(prompt) returns user input."""
    try:
        Interp(write, read, base_dir).run(src)
    except ExitProgram:
        pass
    except (BreakEx, ContinueEx, ReturnEx):
        write("Galti: Break/Continue/Return galat jagah use hua")
    except QuartzError as e:
        write("Galti: %s" % e)
    except Exception as e:
        write("Galti: %s" % e)


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Use: python quartz.py file.qz")
        sys.exit(1)
    path = os.path.abspath(sys.argv[1])
    with open(path, encoding="utf-8") as f:
        run(f.read(), base_dir=os.path.dirname(path))
