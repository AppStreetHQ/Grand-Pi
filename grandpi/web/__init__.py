"""LAN web pages: live timing, championship standings and starting races.

Plain standard-library HTTP (no framework) so it stays light on the Pi Zero 2 W. It runs in a
background thread of the display process; the display publishes a timing snapshot about twice a
second and picks up commands (start a race, pause, ...) once per frame.
"""
