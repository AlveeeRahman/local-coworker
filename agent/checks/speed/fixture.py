#!/usr/bin/env python3
"""A small GTK window for desktop-control tests. Writes what happened to a JSON file."""

import json
import sys
from pathlib import Path

import gi

gi.require_version("Gtk", "3.0")
from gi.repository import Gdk, Gtk

state_path = sys.argv[1]
state = {"clicked": [], "name": "", "submitted": None}


def save():
    Path(state_path).write_text(json.dumps(state))


win = Gtk.Window(title="Order form")
win.set_default_size(900, 560)
win.move(180, 110)
css = Gtk.CssProvider()
css.load_from_data(b"* { font-size: 20px; } button { padding: 14px 26px; }")
Gtk.StyleContext.add_provider_for_screen(Gdk.Screen.get_default(), css, 800)
box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=22, margin=40)
win.add(box)
box.pack_start(Gtk.Label(label="Customer name:", xalign=0), False, False, 0)
entry = Gtk.Entry()
box.pack_start(entry, False, False, 0)


def changed(e):
    state["name"] = e.get_text()
    save()


entry.connect("changed", changed)
row = Gtk.Box(spacing=30)
box.pack_start(row, False, False, 0)
status = Gtk.Label(label="Nothing sent yet", xalign=0)
for label in ("Cancel", "Save draft", "Submit order"):
    b = Gtk.Button(label=label)

    def clicked(_b, label=label):
        state["clicked"].append(label)
        if label == "Submit order":
            state["submitted"] = entry.get_text()
            status.set_text("Order sent for: " + entry.get_text())
        save()

    b.connect("clicked", clicked)
    row.pack_start(b, False, False, 0)
box.pack_start(status, False, False, 0)
win.connect("destroy", Gtk.main_quit)
win.show_all()
save()
Gtk.main()
