# Web tools: domains for the DNS allow list (#45)

Observed Dec 3, 2026 by loading each site's front page in headless Chrome with a network log, then
removing Chrome's own background hosts. Source of truth: `source.domains` in `catalog/software.yml`.

**Limits:** front page only. A tool may fetch more after a click (sound files, sign-in). Test each one
on a PC once deny-by-default is on (#33), and add what breaks.

**Current state:** every required domain below already resolves from kidpc-leo through the PC DNS
(10.42.67.251, .250). The filter already blocks `doubleclick` and `google-analytics` (0.0.0.0) and the
sites still load their pages. Nothing to change until #33 turns on deny-by-default.

| Menu name | Site | Required domains | Optional (leave blocked) |
| --- | --- | --- | --- |
| Beatbox Band | Incredibox | www.incredibox.com | analytics.incredibox.com |
| Music Playground | Chrome Music Lab | musiclab.chromeexperiments.com, gweb-musiclab-site.appspot.com, ajax.googleapis.com, fonts.googleapis.com, fonts.gstatic.com | www.google-analytics.com, www.googletagmanager.com |
| Play Piano | Virtual Piano | virtualpiano.net, challenges.cloudflare.com | a.nel.cloudflare.com |
| Make Game Music | BeepBox | www.beepbox.co, cdn.jsdelivr.net, fonts.googleapis.com, fonts.gstatic.com | none |
| Musical Colors | Patatap | patatap.com | storage.googleapis.com (unverified) |
| Musical Words | Typatone | typatone.com, use.typekit.net, p.typekit.net | storage.googleapis.com (unverified) |
| Make 3D Shapes | Tinkercad | www.tinkercad.com, static.tinkercad.com, editor.tinkercad.com, api-reader-prd.tinkercad.com, swc.autodesk.com, www.recaptcha.net | kidsafe.com |

Not allowed on purpose: the Spotify, YouTube and doubleclick hosts that Patatap and Typatone pull in
for embeds and ads. They are not needed for the tool.

Tinkercad needs a sign-in (Autodesk). Its sign-in hosts were not seen on the front page. Decide on a
kid account first (age and consent), then observe the sign-in hosts.

## Rules to paste (AdGuard syntax, unverified for the PC DNS product)

```
@@||ajax.googleapis.com^
@@||api-reader-prd.tinkercad.com^
@@||cdn.jsdelivr.net^
@@||challenges.cloudflare.com^
@@||editor.tinkercad.com^
@@||fonts.googleapis.com^
@@||fonts.gstatic.com^
@@||gweb-musiclab-site.appspot.com^
@@||musiclab.chromeexperiments.com^
@@||p.typekit.net^
@@||patatap.com^
@@||static.tinkercad.com^
@@||swc.autodesk.com^
@@||typatone.com^
@@||use.typekit.net^
@@||virtualpiano.net^
@@||www.beepbox.co^
@@||www.incredibox.com^
@@||www.recaptcha.net^
@@||www.tinkercad.com^
```

## Gaia Sky first run (not a web tool)

Gaia Sky downloads about 200 MB of star data into each user's home on first run from
`gaia.ari.uni-heidelberg.de`. Allow that host, or the app opens empty. Seen on kidpc-leo, Dec 3.
