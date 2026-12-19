import sys, gi
gi.require_version('Gtk','3.0'); gi.require_version('GtkLayerShell','0.1')
from gi.repository import Gtk, GtkLayerShell, GdkPixbuf
w = Gtk.Window(); w.set_title("openview-backdrop")
GtkLayerShell.init_for_window(w)
GtkLayerShell.set_layer(w, GtkLayerShell.Layer.BOTTOM)
GtkLayerShell.set_namespace(w, "openview-backdrop")
for e in (GtkLayerShell.Edge.TOP, GtkLayerShell.Edge.BOTTOM, GtkLayerShell.Edge.LEFT, GtkLayerShell.Edge.RIGHT):
    GtkLayerShell.set_anchor(w, e, True)
GtkLayerShell.set_exclusive_zone(w, -1)
GtkLayerShell.set_keyboard_mode(w, GtkLayerShell.KeyboardMode.NONE)
pb = GdkPixbuf.Pixbuf.new_from_file(sys.argv[1])
w.add(Gtk.Image.new_from_pixbuf(pb)); w.show_all()
w.connect("destroy", Gtk.main_quit); Gtk.main()
