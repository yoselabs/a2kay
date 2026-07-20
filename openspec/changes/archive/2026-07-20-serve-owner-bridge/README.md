# serve-owner-bridge

A macOS menu-bar app that supervises the shared a2kay daemon: launch = one owning
core comes up, Quit = clean teardown, the tray icon shows status/version and offers
Restart + "copy .mcp.json snippet". The daemon mechanism (attach over loopback HTTP,
token gate, status probe, version-skew handshake) already shipped in
`serve-owner-conflict-error`; this change is the ergonomics/distribution layer that
makes the human-run daemon pleasant to own.
