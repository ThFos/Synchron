"""Greek / English texts of the app."""
from __future__ import annotations

import sys

from PySide6.QtCore import QLocale, QObject, QSettings, Signal

IS_MAC = sys.platform == "darwin"
IS_WIN = sys.platform.startswith("win")

LANGS = {"el": "Ελληνικά", "en": "English"}

T: dict[str, tuple[str, str]] = {
    # app / window
    "app.title": ("Synchron — Συγχρονισμός μεταγλώττισης", "Synchron — Video / Voice Sync"),
    "untitled": ("Χωρίς τίτλο", "Untitled"),
    "edited": ("με αλλαγές", "edited"),

    # menus
    "menu.file": ("Αρχείο", "File"),
    "menu.edit": ("Επεξεργασία", "Edit"),
    "act.undo": ("Αναίρεση", "Undo"),
    "act.undo.tip": ("Αναίρεση της τελευταίας αλλαγής", "Undo the last change"),
    "act.redo": ("Επανάληψη", "Redo"),
    "act.redo.tip": ("Επανάληψη της αλλαγής που αναιρέθηκε", "Redo the undone change"),
    "status.undo": ("Αναίρεση", "Undo"),
    "status.preview_prep": ("Προετοιμασία ήχου προεπισκόπησης…", "Preparing preview audio…"),
    "status.preview_ready": ("Ο ήχος προεπισκόπησης είναι έτοιμος.", "Preview audio is ready."),
    "status.redo": ("Επανάληψη", "Redo"),
    "menu.view": ("Προβολή", "View"),
    "menu.help": ("Βοήθεια", "Help"),
    "menu.tools": ("Εργαλεία", "Tools"),
    "menu.recent": ("Πρόσφατα έργα", "Recent projects"),
    "menu.recent.clear": ("Καθαρισμός λίστας", "Clear list"),
    "menu.recent.none": ("(κανένα)", "(none)"),
    "menu.language": ("Γλώσσα", "Language"),
    "menu.theme": ("Εμφάνιση", "Theme"),
    "menu.theme.system": ("Όπως το σύστημα", "Same as the system"),
    "menu.theme.light": ("Φωτεινή", "Light"),
    "menu.theme.dark": ("Σκούρα", "Dark"),
    "theme.to_light": ("Αλλαγή σε φωτεινή εμφάνιση", "Switch to the light theme"),
    "theme.to_dark": ("Αλλαγή σε σκούρα εμφάνιση", "Switch to the dark theme"),
    "menu.reader": ("Σύγκριση σκηνών: διάβασμα με", "Compare scenes: read with"),
    "menu.reader.auto": ("Αυτόματα (δοκιμάζει ποιο είναι πιο γρήγορο)", "Automatic (tries which one is faster)"),
    "menu.reader.cpu": ("Επεξεργαστής (CPU)", "Processor (CPU)"),
    "menu.reader.gpu": ("Κάρτα γραφικών (GPU)", "Graphics card (GPU)"),
    "menu.expand_all": ("Άνοιγμα όλων των ενοτήτων", "Expand all sections"),
    "menu.collapse_all": ("Κλείσιμο όλων των ενοτήτων", "Collapse all sections"),
    "menu.preset_save": ("Αποθήκευση ρυθμίσεων ως πρότυπο…", "Save settings as preset…"),
    "menu.preset_load": ("Φόρτωση προτύπου ρυθμίσεων…", "Load settings preset…"),
    "menu.save_as": ("Αποθήκευση ως…", "Save as…"),
    "menu.about": ("Σχετικά με το Synchron", "About Synchron"),
    "menu.whatsnew": ("Τι νέο υπάρχει", "What's new"),
    "menu.tour": ("Νέες λειτουργίες με εικόνες…", "New features in pictures…"),
    "menu.updates": ("Έλεγχος για ενημερώσεις…", "Check for updates…"),
    "menu.updates_auto": ("Έλεγχος για ενημερώσεις στην εκκίνηση", "Check for updates at startup"),
    "menu.log": ("Άνοιγμα φακέλου καταγραφής", "Open log folder"),
    # the new features, step by step
    "tour.title": ("Νέες λειτουργίες", "New features"),
    "tour.next": ("Επόμενη έκδοση", "Next version"),
    "tour.step": ("Βήμα {i} από {n}", "Step {i} of {n}"),
    "tour.back": ("Πίσω", "Back"),
    "tour.next_step": ("Επόμενο", "Next"),
    "tour.done": ("Τέλος", "Done"),
    "upd.title": ("Ενημερώσεις", "Updates"),
    "upd.checking": ("Έλεγχος για ενημερώσεις…", "Checking for updates…"),
    "upd.available": ("Υπάρχει νέα έκδοση του Synchron: <b>{v}</b> (έχεις την {cur}).",
                      "A new version of Synchron is available: <b>{v}</b> (you have {cur})."),
    "upd.notice": ("Νέα έκδοση: Synchron {v}", "New version: Synchron {v}"),
    "upd.download": ("Λήψη", "Download"),
    "upd.notes": ("Τι νέο έχει", "What's new"),
    "upd.skip": ("Παράλειψη αυτής της έκδοσης", "Skip this version"),
    "upd.close": ("Κλείσιμο", "Close"),
    "upd.latest": ("Έχεις την τελευταία έκδοση ({v}).", "You have the latest version ({v})."),
    "upd.failed": ("Δεν ήταν δυνατός ο έλεγχος για ενημερώσεις αυτή τη στιγμή. Δοκίμασε ξανά αργότερα.",
                   "Couldn't check for updates right now. Please try again later."),

    # actions / toolbar
    "act.new": ("Νέο", "New"),
    "act.new.tip": ("Νέο έργο", "New project"),
    "act.open": ("Άνοιγμα", "Open"),
    "act.open.tip": ("Άνοιγμα αποθηκευμένου έργου", "Open a saved project"),
    "act.save": ("Αποθήκευση", "Save"),
    "act.save.tip": ("Αποθήκευση έργου για να συνεχίσεις αργότερα", "Save the project to continue later"),
    "act.video": ("Βίντεο", "Video"),
    "act.video.tip": ("Επιλογή βίντεο", "Choose the video"),
    "act.dub": ("Μεταγλώττιση", "Dub"),
    "act.dub.tip": ("Επιλογή ήχου μεταγλώττισης (αρχείο ήχου ή βίντεο)", "Choose the dub audio (audio or video file)"),
    "act.export": ("Εξαγωγή…", "Export…"),
    "act.export.tip": ("Δημιουργία νέου αρχείου με τη μεταγλώττιση", "Create a new file with the dub"),
    "act.export_sound": ("Μόνο ο ήχος της μεταγλώττισης…", "Only the dub's sound…"),
    "act.export_sound.tip": ("Αρχείο ήχου με τη μεταγλώττιση συγχρονισμένη, όπως θα ήταν μέσα στο βίντεο",
                             "A sound file with the synced dub, as it would be in the video"),
    "act.help": ("Βοήθεια", "Help"),

    # welcome page
    "welcome.title": ("Ξεκίνα σέρνοντας εδώ τα αρχεία σου", "Start by dragging your files here"),
    "welcome.sub": ("Ένα βίντεο και τον ήχο της μεταγλώττισης — ή διάλεξέ τα με τα κουμπιά.",
                    "A video and the dub audio — or pick them with the buttons."),
    "welcome.pick_video": ("Επιλογή βίντεο…", "Choose video…"),
    "welcome.pick_dub": ("Επιλογή μεταγλώττισης…", "Choose dub…"),
    "welcome.open_project": ("Άνοιγμα έργου…", "Open project…"),
    "welcome.recent": ("Πρόσφατα έργα", "Recent projects"),

    # sections
    "sec.files": ("Αρχεία", "Files"),
    "sec.offset": ("Μετατόπιση (offset)", "Offset"),
    "sec.speed": ("Ταχύτητα / fps", "Speed / fps"),
    "sec.cuts": ("Κοψίματα (παύσεις)", "Cuts (pauses)"),
    "sec.summary": ("Σύνοψη", "Summary"),
    "sec.stretch": ("Χειροκίνητη ρύθμιση ταχύτητας", "Manual speed adjustment"),

    # files
    "files.video": ("Βίντεο", "Video"),
    "files.dub": ("Μεταγλώττιση", "Dub"),
    "files.none": ("Δεν έχει επιλεγεί", "Not chosen"),
    "files.choose": ("Επιλογή…", "Choose…"),
    "files.change": ("Αλλαγή…", "Change…"),
    "files.count": ("{n} από 2", "{n} of 2"),
    "files.drop_hint": ("Μπορείς και να σύρεις αρχεία πάνω στο παράθυρο.", "You can also drag files onto the window."),
    "files.channels": ("{n} κανάλια", "{n} ch"),
    "files.track.tip": ("Ποιο κομμάτι ήχου του αρχείου είναι η μεταγλώττιση", "Which audio track of the file is the dub"),
    "files.video_track.tip": ("Με ποιο κομμάτι ήχου του βίντεο συγκρίνεται η μεταγλώττιση (η εξαγωγή δεν αλλάζει)",
                              "Which audio track of the video the dub is compared with (the export doesn't change)"),
    "files.no_audio": ("χωρίς ήχο", "no audio"),
    "files.loading": ("Φόρτωση κυματομορφής…", "Loading waveform…"),

    # offset
    "off.label": ("Μετατόπιση", "Offset"),
    "off.frames": ("= {f} καρέ στα {fps} fps", "= {f} frames @ {fps} fps"),
    "off.tip": ("Βελάκια: ±1 ms · με Shift: ±10 ms", "Arrows: ±1 ms · with Shift: ±10 ms"),
    "off.hint": ("Θετικό: η μεταγλώττιση ξεκινά αργότερα · Αρνητικό: νωρίτερα.\n"
                 "Μπορείς και να σύρεις την κάτω κυματομορφή (μεταγλώττιση) με το ποντίκι.",
                 "Positive: the dub starts later · Negative: earlier.\n"
                 "You can also drag the lower (dub) waveform with the mouse."),
    "wf.tip": ("Κλικ: πήγαινε εκεί (Space για αναπαραγωγή από εκεί)\n"
               "Σύρσιμο πάνω (βίντεο): κύλιση στον χρόνο\n"
               "Σύρσιμο κάτω (μεταγλώττιση): αλλαγή μετατόπισης· με κοψίματα, μετακίνηση ενός κομματιού\n"
               "Ροδέλα: ζουμ · Shift + ροδέλα ή οριζόντια κύλιση: αριστερά / δεξιά\n"
               "Επαναφορά ζουμ: κουμπί «Επαναφορά» κάτω από την κυματομορφή",
               "Click: go there (Space plays from there)\n"
               "Drag top (video): scrub through time\n"
               "Drag bottom (dub): change the offset; with cuts, move one part\n"
               "Wheel: zoom · Shift + wheel or sideways scroll: left / right\n"
               "Reset zoom: the “Reset” button under the waveform"),
    "start.found": ("Πρώτος ήχος: βίντεο {v} · μεταγλώττιση {d}", "First sound: video {v} · dub {d}"),
    "start.silent": ("κανένας", "none"),
    "start.match": ("Ταίριασμα των ενάρξεων", "Match the starts"),
    "start.match.tip": ("Βάζει τον πρώτο ήχο της μεταγλώττισης εκεί που αρχίζει ο ήχος του βίντεο",
                        "Puts the dub's first sound where the video's sound starts"),
    "start.lock": ("Κλείδωμα της έναρξης", "Lock the start"),
    "start.lock.tip": ("Όταν αλλάζεις τα fps ή την ταχύτητα, η μετατόπιση διορθώνεται μόνη της\n"
                       "ώστε η αρχή της μεταγλώττισης να μένει στο ίδιο σημείο του βίντεο.",
                       "When you change the fps or the speed, the offset is corrected by itself\n"
                       "so that the dub's start stays at the same point of the video."),
    "off.frame_back": ("−1 καρέ", "−1 frame"),
    "off.frame_fwd": ("+1 καρέ", "+1 frame"),
    "off.reset": ("Μηδενισμός", "Reset"),
    "sec.preview": ("Προεπισκόπηση", "Preview"),
    "pv.latency": ("Καθυστέρηση ηχείων / ακουστικών", "Speaker / headphone delay"),
    "pv.latency.hint": ("Αν στην προεπισκόπηση ο ήχος ακούγεται λίγο μετά την εικόνα (συνήθως με Bluetooth / "
                        "AirPods: 150–250 ms), γράψε εδώ πόση είναι η καθυστέρηση. Επηρεάζει ΜΟΝΟ την "
                        "προεπισκόπηση — όχι την εξαγωγή.",
                        "If in the preview the sound is heard a little after the picture (usually with Bluetooth / "
                        "AirPods: 150–250 ms), enter the delay here. It affects ONLY the preview — not the export."),
    "off.lock": ("Κλείδωμα από το ποντίκι", "Lock against the mouse"),
    "pl.play": ("Αναπαραγωγή (Space)", "Play (Space)"),
    "pl.pause": ("Παύση (Space)", "Pause (Space)"),
    "pl.volume": ("Ένταση μεταγλώττισης", "Dub volume"),
    "pl.volume.tip": ("Ένταση μεταγλώττισης · διπλό κλικ: η αρχική", "Dub volume · double click: the usual one"),
    "pl.time": ("Χρόνος βίντεο", "Video time"),
    "off.lock.tip": ("Όταν είναι κλειδωμένο, το σύρσιμο στην κυματομορφή δεν αλλάζει τη μετατόπιση\n"
                     "(μόνο μετακινεί τη θέση αναπαραγωγής). Κουμπιά και πλήκτρα δουλεύουν κανονικά. Πλήκτρο: L",
                     "When locked, dragging the waveform does not change the offset\n"
                     "(it only moves the playhead). Buttons and keys still work. Key: L"),

    # speed
    "fps.enable": ("Διόρθωση διαφοράς fps", "Correct an fps difference"),
    "fps.hint": ("Χρειάζεται όταν ο συγχρονισμός είναι σωστός στην αρχή αλλά «φεύγει» σιγά σιγά.",
                 "Needed when sync is right at the start but drifts more and more."),
    "fps.audio": ("Fps μεταγλώττισης:", "Dub fps:"),
    "fps.video": ("Fps βίντεο:", "Video fps:"),
    "fps.guessed": ("Τα fps της μεταγλώττισης υπολογίστηκαν από τη διάρκειά της σε σχέση με το βίντεο.",
                    "The dub's fps is estimated from its length compared to the video's."),
    "fps.unknown": ("Οι διάρκειες δεν δείχνουν τα fps της μεταγλώττισης. Αν ο συγχρονισμός φεύγει, διάλεξέ τα.",
                    "The lengths don't show the dub's fps. If the sync drifts, choose it yourself."),
    "fps.suggest": ("Η μεταγλώττιση είναι {pct:+.1f}% σε διάρκεια σε σχέση με το βίντεο — "
                    "μάλλον φτιάχτηκε για {a} fps ενώ το βίντεο είναι {v} fps.",
                    "The dub is {pct:+.1f}% in length compared to the video — "
                    "it was probably made for {a} fps while the video is {v} fps."),
    "fps.apply": ("Εφαρμογή", "Apply"),
    "str.enable": ("Χειροκίνητη αλλαγή ταχύτητας", "Manual speed change"),
    "str.factor": ("Συντελεστής", "Factor"),
    "str.factor.tip": ("Βελάκια: ±0.0001 · με Shift: ±0.001", "Arrows: ±0.0001 · with Shift: ±0.001"),
    "str.pitch": ("Διατήρηση χροιάς φωνής", "Preserve voice pitch"),
    "str.hint": (">1 = πιο γρήγορα / πιο σύντομα · <1 = πιο αργά / πιο μακριά. Βήμα 0.0001, με Shift 0.001.",
                 ">1 = faster / shorter · <1 = slower / longer. Step 0.0001, with Shift 0.001."),
    "str.pitch.hint": ("Για κάθε αλλαγή ταχύτητας (fps και χειροκίνητη). Όταν είναι κλειστό, η φωνή γίνεται "
                       "λίγο πιο ψιλή / πιο βαθιά μαζί με την ταχύτητα, όπως στο PAL — έτσι επιστρέφει "
                       "η αρχική χροιά όταν διορθώνεις 25 → 23.976.",
                       "For every speed change (fps and manual). When off, the voice gets slightly higher / "
                       "deeper with the speed, as with PAL — this brings back the original pitch when "
                       "correcting 25 → 23.976."),

    # summary
    "sum.tempo": ("Ταχύτητα μεταγλώττισης", "Dub speed"),
    "sum.offset": ("Μετατόπιση", "Offset"),
    "sum.drift": ("Διόρθωση στο τέλος", "Correction at the end"),
    "sum.audio": ("Ήχος μεταγλώττισης", "Dub audio"),
    "sum.unchanged": ("αμετάβλητη", "unchanged"),
    "sum.none": ("—", "—"),

    # export
    "exp.title": ("Εξαγωγή", "Export"),
    "exp.title_sound": ("Εξαγωγή μόνο του ήχου", "Export only the sound"),
    "exp.next": ("Αποθήκευση ως…", "Save as…"),
    "exp.remembered": ("Οι επιλογές μένουν για την επόμενη εξαγωγή.", "These choices are kept for the next export."),
    "exp.container": ("Μορφή αρχείου", "File format"),
    "exp.mp4": ("MP4 — παίζει παντού", "MP4 — plays everywhere"),
    "exp.mkv": ("MKV — δέχεται κάθε ήχο", "MKV — takes any audio"),
    "exp.codec": ("Ήχος", "Audio"),
    "exp.auto": ("Ίδιος με τη μεταγλώττιση (αυτόματα)", "Same as dub (auto)"),
    "exp.copy": ("Αντιγραφή αν αλλάζει μόνο η μετατόπιση", "Copy if only the offset changes"),
    "exp.copy.tip": ("Ο ήχος αντιγράφεται αυτούσιος και απλώς μετατοπίζεται (όπως το delay στο MKVToolNix).\n"
                     "Ο codec που επέλεξες χρησιμοποιείται μόνο όταν αλλάζει η ταχύτητα.",
                     "The audio is copied untouched and just shifted (like MKVToolNix delay).\n"
                     "The chosen codec is used only when the speed changes."),
    "exp.keep": ("Κράτα και τον αρχικό ήχο ως 2ο κανάλι", "Keep the original audio as a 2nd track"),
    "exp.lang": ("Γλώσσα μεταγλώττισης", "Dub language"),
    "exp.lang.tip": ("Γράφεται στο κομμάτι της μεταγλώττισης, ώστε οι players (Plex, Jellyfin, τηλεοράσεις) "
                     "να τη διαλέγουν σωστά.",
                     "Written on the dub track, so players (Plex, Jellyfin, TVs) pick it correctly."),
    "dublang.gre": ("Ελληνικά", "Greek"),
    "dublang.eng": ("Αγγλικά", "English"),
    "dublang.fre": ("Γαλλικά", "French"),
    "dublang.ger": ("Γερμανικά", "German"),
    "dublang.ita": ("Ιταλικά", "Italian"),
    "dublang.spa": ("Ισπανικά", "Spanish"),
    "dublang.tur": ("Τουρκικά", "Turkish"),
    "dublang.und": ("Χωρίς ένδειξη", "Not set"),
    "exp.bitrate": ("Bitrate ήχου", "Audio bitrate"),
    "exp.bitrate.tip": ("Κενό: η ίδια ποιότητα με τη μεταγλώττιση, υπολογισμένη για τον codec (π.χ. AAC 256k → "
                        "AC3 448k). Γράψε τιμή (π.χ. 384k) για σταθερό bitrate.",
                        "Empty: the same quality as the dub, worked out for the codec (e.g. AAC 256k → AC3 448k). "
                        "Type a value (e.g. 384k) for a fixed bitrate."),
    "exp.bitrate.auto": ("ίδια ποιότητα", "same quality"),
    "exp.transcode": ("Επανακωδικοποίηση βίντεο (αργό)", "Re-encode video (slow)"),
    "exp.transcode.tip": ("Κανονικά το βίντεο αντιγράφεται χωρίς απώλεια. Ενεργοποίησέ το μόνο αν το χρειάζεσαι.",
                          "Normally the video is copied losslessly. Turn on only if you need it."),
    "exp.hwaccel": ("Επιτάχυνση υλικού", "Hardware acceleration"),
    "exp.quality": ("Ποιότητα βίντεο (CRF)", "Video quality (CRF)"),
    "exp.quality.tip": ("Μικρότερο = καλύτερη ποιότητα, μεγαλύτερο αρχείο. 18–23 είναι καλές τιμές.",
                        "Lower = better quality, bigger file. 18–23 are good values."),
    "exp.sdr": ("Μετατροπή HDR σε SDR", "Convert HDR to SDR"),
    "exp.sdr.tip": ("Κλειστό: το βίντεο μένει HDR (HEVC 10-bit). Ανοιχτό: κανονικά χρώματα (H.264 8-bit), για να "
                    "παίζει και όπου δεν υπάρχει HDR.",
                    "Off: the video stays HDR (HEVC 10-bit). On: normal colours (H.264 8-bit), so that it also plays "
                    "where there is no HDR."),
    "exp.more": ("Άλλες επιλογές εξαγωγής", "More ways to export"),
    "exp.button": ("Εξαγωγή…", "Export…"),

    # dub handling descriptions
    "how.copy": ("αντιγραφή χωρίς επανακωδικοποίηση, μετατοπισμένος {ms:+.0f} ms",
                 "copied without re-encoding, shifted {ms:+.0f} ms"),
    "how.encode": ("κωδικοποίηση σε {codec}{br}", "encoded to {codec}{br}"),
    "how.because_speed": ("επειδή αλλάζει η ταχύτητα", "because the speed changes"),
    "how.because_container": ("επειδή το {c} δεν τον δέχεται ως έχει", "because {c} does not take it as is"),
    "how.because_unknown": ("άγνωστος codec μεταγλώττισης", "unknown dub codec"),
    "how.lossless": (" (χωρίς απώλειες)", " (lossless)"),
    "how.apple_br": (" (η Apple διαλέγει το κοντινότερο επιτρεπτό bitrate)", " (Apple picks the nearest allowed bitrate)"),
    "warn.no_mp4": ("Ο {c} δεν μπαίνει σε MP4 — διάλεξε MKV.", "{c} cannot go in MP4 — choose MKV."),
    "warn.video_mp4": ("Το βίντεο ({v}) δεν μπαίνει σε MP4 όπως είναι. Διάλεξε MKV ή άναψε «Επανακωδικοποίηση βίντεο (αργό)».",
                       "The video ({v}) can't go into MP4 as it is. Choose MKV or turn on “Re-encode video (slow)”."),
    "done.video_fallback": ("\n\nΣημείωση: η κάρτα γραφικών ({hw}) δεν μπόρεσε να κωδικοποιήσει το βίντεο, οπότε "
                            "έγινε με τον επεξεργαστή (πιο αργά, ίδια ποιότητα).",
                            "\n\nNote: the graphics card ({hw}) could not encode the video, so the processor "
                            "was used instead (slower, same quality)."),
    "warn.downmix": ("Ο {c} φτάνει ως {max} — ο ήχος {src} θα γίνει {max} (downmix). Για όλα τα κανάλια: {alt}.",
                     "{c} goes up to {max} — the {src} audio will become {max} (downmix). To keep every channel: {alt}."),
    "warn.exp_mp4": ("Ο {c} σε MP4 παίζει σε λίγα προγράμματα — προτείνεται MKV.",
                     "{c} in MP4 plays in few players — MKV recommended."),


    # cuts
    "cut.hint": ("Αν το βίντεο έχει παύσεις / μαύρες οθόνες που δεν υπάρχουν στη μεταγλώττιση, κόψε τη "
                 "μεταγλώττιση εκεί και βάλε κενό ίσο με την παύση — το υπόλοιπο μετακινείται στο σωστό σημείο. "
                 "Αρνητικό κενό = αφαιρεί ήχο από τη μεταγλώττιση.",
                 "If the video has pauses / black screens that the dub does not have, cut the dub there and insert "
                 "a gap as long as the pause — the rest moves to the right place. A negative gap removes dub audio."),
    "cut.here": ("✂  Κόψιμο εδώ", "✂  Cut here"),
    "cut.here.tip": ("Κόβει τη μεταγλώττιση στη θέση αναπαραγωγής (πλήκτρο C)",
                     "Cuts the dub at the playhead (key C)"),
    "cut.detect": ("Εύρεση μαύρων οθονών", "Find black screens"),
    "cut.detect.tip": ("Βρίσκει τις μαύρες οθόνες του βίντεο και προτείνει κοψίματα. Αν η μεταγλώττιση έχει εικόνα, "
                       "το κενό είναι μόνο όσο διαφέρουν οι δικές της",
                       "Finds the black screens in the video and suggests cuts. If the dub has a picture, the "
                       "gap is only the difference from its own black screens"),
    "cut.detecting": ("Αναζήτηση μαύρων οθονών… {p}%", "Looking for black screens… {p}%"),
    "cut.cancel": ("Ακύρωση", "Cancel"),
    "cut.found": ("Βρέθηκαν {n} μαύρες οθόνες. Τσέκαρε όσες θέλεις και πάτα «Προσθήκη».",
                  "Found {n} black screens. Tick the ones you want and press “Add”."),
    "cut.found_none": ("Δεν βρέθηκαν μαύρες οθόνες στη μέση του βίντεο.", "No black screens found inside the video."),
    "cut.found_cut": ("Οι μαύρες οθόνες έχουν ήδη κοψίματα.", "The black screens already have cuts."),
    "cut.black_item": ("■  {a} – {b}   (κενό {d:+.1f} s)", "■  {a} – {b}   (gap {d:+.1f} s)"),
    "cut.black_same": ("■  {a} – {b}   (χωρίς κενό)", "■  {a} – {b}   (no gap)"),
    "cut.black_sound": ("■  {a} – {b}   (ο ήχος συνεχίζει)", "■  {a} – {b}   (the sound goes on)"),
    "cut.add_selected": ("Προσθήκη ως κοψίματα", "Add as cuts"),
    # comparing the scenes
    "scene.compare": ("Σύγκριση σκηνών", "Compare scenes"),
    "scene.compare.tip": ("Όταν και η μεταγλώττιση είναι βίντεο: συγκρίνει τις εικόνες και βρίσκει ταχύτητα, "
                          "μετατόπιση και σκηνές που υπάρχουν μόνο στο ένα",
                          "When the dub is a video too: compares the pictures and finds the speed, the offset and "
                          "the scenes that only one of them has"),
    "scene.comparing": ("Σύγκριση σκηνών… {p}% · {how}", "Comparing scenes… {p}% · {how}"),
    "scene.reader.auto": ("δοκιμή CPU / GPU", "trying CPU / GPU"),
    "scene.reader.cpu": ("με CPU", "on the CPU"),
    "scene.reader.gpu": ("με GPU", "on the GPU"),
    "scene.offset": ("Μετατόπιση {off:+.2f} s", "Offset {off:+.2f} s"),
    "scene.cut": ("1 κόψιμο", "1 cut"),
    "scene.cuts": ("{n} κοψίματα", "{n} cuts"),
    "scene.speed": ("Ταχύτητα {speed}%", "Speed {speed}%"),
    "scene.matched.tip": ("Ταιριάζει το {p:.0f}% των σημείων που συγκρίθηκαν. Κλικ σε μια διαφορά τη δείχνει.",
                          "{p:.0f}% of the places compared match. Click a difference to see it."),
    "scene.only_video": ("{at} · λείπουν {d} από τη μεταγλώττιση", "{at} · {d} missing from the dub"),
    "scene.only_dub": ("{at} · περισσεύουν {d} στη μεταγλώττιση", "{at} · {d} extra in the dub"),
    "scene.other_speed": ("⚠  {a} – {b}   άλλη ταχύτητα ({pct:+.1f}%)", "⚠  {a} – {b}   another speed ({pct:+.1f}%)"),
    "scene.other_speed.note": ("Τα σημεία με ⚠ έχουν άλλη ταχύτητα και δεν διορθώνονται πλήρως.",
                               "The parts marked ⚠ have another speed and can't be fully corrected."),
    "scene.all": ("Όλα τα κοψίματα ({k} από {n})", "All cuts ({k} of {n})"),
    "scene.skipped": ("Μετά από μια σκηνή που δεν κόβεται, η μεταγλώττιση μένει εκτός συγχρονισμού όσο διαρκεί η σκηνή.",
                      "After a scene that isn't cut, the dub stays out of sync by the length of the scene."),
    "scene.apply": ("Εφαρμογή", "Apply"),
    "scene.apply.tip": ("Ορίζει ταχύτητα, μετατόπιση και τα επιλεγμένα κοψίματα (αντικαθιστά τα τωρινά· αναιρείται)",
                        "Sets the speed, the offset and the ticked cuts (replaces the current ones; can be undone)"),
    "scene.need_pictures": ("Η σύγκριση σκηνών χρειάζεται μεταγλώττιση που είναι βίντεο, όχι μόνο ήχος.",
                            "Comparing scenes needs a dub that is a video, not only audio."),
    "scene.no_match": ("Τα δύο βίντεο δεν δείχνουν τις ίδιες εικόνες.",
                       "The two videos don't show the same pictures."),
    "sound.compare": ("Σύγκριση ήχου", "Compare sound"),
    "sound.compare.tip": ("Συγκρίνει τη μουσική και τα εφέ, που είναι συνήθως ίδια σε κάθε γλώσσα: βρίσκει ταχύτητα, "
                          "μετατόπιση και κοψίματα, και όταν η μεταγλώττιση είναι μόνο ήχος",
                          "Compares the music and the effects, which are usually the same in every language: finds the "
                          "speed, the offset and the cuts, also when the dub is only audio"),
    "sound.comparing": ("Σύγκριση ήχου… {p}%", "Comparing sound… {p}%"),
    "sound.need_sound": ("Η σύγκριση ήχου χρειάζεται βίντεο που έχει ήχο.",
                         "Comparing sound needs a video with sound."),
    "sound.no_match": ("Δεν βρέθηκε σίγουρο ταίριασμα: οι δύο ήχοι δεν έχουν αρκετή κοινή μουσική και εφέ.",
                       "No reliable match: the two don't share enough music and effects."),
    "auto.compare": ("Αυτόματος συγχρονισμός", "Automatic sync"),
    "auto.compare.tip": ("Συγκρίνει τον ήχο. Όπου δεν φτάνει, συγκρίνει και τις σκηνές, αν η μεταγλώττιση είναι βίντεο",
                         "Compares the sound. Where that is not enough it also compares the scenes, if the dub is a "
                         "video"),
    "auto.used": ("Ήχος {sound}% · Σκηνές {scenes}%", "Sound {sound}% · Scenes {scenes}%"),
    "auto.no_match": ("Δεν βρέθηκε σίγουρο ταίριασμα, ούτε στον ήχο ούτε στις σκηνές.",
                      "No reliable match, neither in the sound nor in the scenes."),
    # the dub's own picture
    "dubpic.show": ("Εικόνα της μεταγλώττισης", "Show the dub's video"),
    "dubpic.show.tip": ("Δείχνει το βίντεο της μεταγλώττισης πάνω δεξιά. Κλικ πάνω του: μπαίνει διάφανο μπροστά από "
                        "το αρχικό· ξανά κλικ: επιστρέφει στη γωνία",
                        "Shows the dub's video at the top right. Click it to lay it see-through over the original; "
                        "click again to put it back in the corner"),
    "dubpic.opacity": ("Αδιαφάνεια", "Opacity"),
    "dubpic.opacity.tip": ("Πόσο φαίνεται η εικόνα της μεταγλώττισης όταν είναι μπροστά από το αρχικό · "
                           "διπλό κλικ: η αρχική τιμή",
                           "How strongly the dub's video shows when it lies over the original · "
                           "double click: the usual value"),
    "cut.none": ("Δεν υπάρχουν κοψίματα.", "No cuts yet."),
    "cut.gap": ("Κενό", "Gap"),
    "cut.goto": ("Μετάβαση σε αυτό το σημείο", "Go to this point"),
    "cut.clear": ("Διαγραφή όλων", "Delete all"),
    "cut.drag_hint": ("Σύρε ένα κομμάτι στην κάτω κυματομορφή για να μετακινηθεί μόνο αυτό· με {mod}, μαζί με όλα τα "
                      "επόμενα. Δεξί κλικ ή Delete: διαγραφή.",
                      "Drag a part on the lower waveform to move only that one; with {mod}, everything after it too. "
                      "Right click or Delete: delete it."),
    "part.title": ("Κομμάτι {n}:  {a} – {b}", "Part {n}:  {a} – {b}"),
    "part.covered": ("Τα πρώτα {d:.2f} s δεν ακούγονται: τα σκεπάζει προηγούμενο κομμάτι.",
                     "The first {d:.2f} s aren't heard: an earlier part covers them."),
    "part.covers": ("Σκεπάζει τα πρώτα {d:.2f} s του επόμενου κομματιού.",
                    "Covers the first {d:.2f} s of the next part."),
    "part.deleted": ("Διαγραμμένο: εδώ δεν ακούγεται τίποτα και τα άλλα μένουν στη θέση τους.",
                     "Deleted: nothing is heard here, and the others stay where they are."),
    "part.delete": ("Διαγραφή κομματιού", "Delete part"),
    "part.restore": ("Επαναφορά κομματιού", "Bring part back"),
    "part.join": ("Ένωση με το προηγούμενο", "Join with previous"),
    "part.only_one": ("Είναι το μόνο κομμάτι που ακούγεται.", "It is the only part that is heard."),
    "part.no_room": ("Δεν χωράει: ένα άλλο κομμάτι έχει μετακινηθεί στη θέση του.",
                     "It doesn't fit: another part was moved to its place."),
    "cut.need_video": ("Διάλεξε πρώτα βίντεο.", "Choose a video first."),
    "cut.need_dub": ("Διάλεξε πρώτα μεταγλώττιση.", "Choose a dub first."),
    "cut.exists": ("Υπάρχει ήδη κόψιμο σε αυτό το σημείο.", "There is already a cut at this point."),
    "sum.cuts": ("Κοψίματα", "Cuts"),
    "sum.cuts_val": ("{n} · σύνολο {t:+.2f} s", "{n} · total {t:+.2f} s"),
    "how.because_cuts": ("λόγω κοψιμάτων", "because of the cuts"),
    "how.because_offset": ("επειδή σκέτος ο ήχος δεν κρατά μετατόπιση", "because audio alone can't hold an offset"),

    # status / messages
    "status.ready": ("Έτοιμο. Διάλεξε βίντεο και μεταγλώττιση.", "Ready. Choose a video and a dub."),
    "status.exporting": ("Εξαγωγή… {p}%", "Exporting… {p}%"),
    "status.exported": ("Εξήχθη: {name}", "Exported: {name}"),
    "status.saved": ("Το έργο αποθηκεύτηκε: {name}", "Project saved: {name}"),
    "status.loaded": ("Άνοιξε το έργο: {name}", "Opened project: {name}"),
    "status.resumed": ("Συνέχεια από εκεί που είχες μείνει.", "Continued where you left off."),
    "dlg.open_video": ("Επιλογή βίντεο", "Choose video"),
    "dlg.open_dub": ("Επιλογή μεταγλώττισης", "Choose dub"),
    "dlg.filter_video": ("Βίντεο", "Video"),
    "dlg.filter_dub": ("Ήχος ή βίντεο", "Audio or video"),
    "dlg.filter_all": ("Όλα τα αρχεία", "All files"),
    "dlg.filter_project": ("Έργο Synchron", "Synchron project"),
    "dlg.filter_preset": ("Πρότυπο ρυθμίσεων Synchron", "Synchron settings preset"),
    "dlg.export_title": ("Αποθήκευση νέου αρχείου", "Save the new file"),
    "sound.wav": ("WAV — ανοίγει παντού, μεγάλο αρχείο", "WAV — opens everywhere, big file"),
    "sound.mp3": ("MP3 — μικρό αρχείο, στερεοφωνικό", "MP3 — small file, stereo"),
    "sound.mka": ("MKA — ίδιος ήχος με του βίντεο", "MKA — the same audio as in the video"),
    "err.export_over": ("Αυτό είναι το αρχικό βίντεο ή η αρχική μεταγλώττιση. Διάλεξε άλλο όνομα.",
                        "That is the original video or dub. Choose another name."),
    "dlg.export_suffix": ("μεταγλώττιση", "dub"),
    "err.title": ("Κάτι πήγε στραβά", "Something went wrong"),
    "err.probe": ("Δεν μπόρεσα να διαβάσω το αρχείο:\n{file}\n\n{err}", "Could not read the file:\n{file}\n\n{err}"),
    "err.no_sound": ("Αυτό το αρχείο δεν έχει ήχο, οπότε δεν μπορεί να είναι η μεταγλώττιση:\n{file}",
                     "This file has no sound, so it can't be the dub:\n{file}"),
    "err.need_both": ("Διάλεξε πρώτα βίντεο και μεταγλώττιση.", "Choose a video and a dub first."),
    "ask.quit_export.title": ("Η εξαγωγή δεν έχει τελειώσει", "The export hasn't finished"),
    "ask.quit_export.text": ("Αν κλείσεις τώρα, η εξαγωγή σταματά και το μισό αρχείο σβήνεται.\n\n{name}",
                             "If you close now the export stops and the unfinished file is deleted.\n\n{name}"),
    "ask.quit_export.stop": ("Διακοπή και κλείσιμο", "Stop and close"),
    "ask.quit_export.wait": ("Συνέχεια εξαγωγής", "Keep exporting"),
    "cut.clipped": ("Αφαιρεί λιγότερο από όσο ζητάς: σταματά στο επόμενο κόψιμο / στο τέλος της μεταγλώττισης.",
                    "Removes less than asked: it stops at the next cut / the end of the dub."),
    "err.export": ("Η εξαγωγή απέτυχε:\n\n{err}", "Export failed:\n\n{err}"),
    "err.ffmpeg": ("Δεν βρέθηκε το FFmpeg.", "FFmpeg was not found."),
    "done.title": ("Έτοιμο!", "Done!"),
    "done.text": ("Το νέο αρχείο δημιουργήθηκε:\n{path}", "The new file was created:\n{path}"),
    "done.fallback": ("\n\nΣημείωση: ο encoder «{a}» δεν δέχτηκε αυτόν τον ήχο, οπότε χρησιμοποιήθηκε αυτόματα "
                      "ο «{b}» στα {br}.",
                      "\n\nNote: the “{a}” encoder did not accept this audio, so “{b}” at {br} was used "
                      "automatically."),
    "done.reveal": ("Εμφάνιση στο Finder", "Show in Finder"),
    "done.reveal.win": ("Εμφάνιση στην Εξερεύνηση", "Show in Explorer"),
    "done.reveal.other": ("Άνοιγμα φακέλου", "Open folder"),
    "done.play": ("Άνοιγμα", "Open"),
    "done.ok": ("OK", "OK"),
    "ask.save.title": ("Αποθήκευση αλλαγών;", "Save changes?"),
    "ask.save.text": ("Θέλεις να αποθηκεύσεις το έργο «{name}» πριν συνεχίσεις;",
                      "Do you want to save the project “{name}” before continuing?"),
    "ask.save.yes": ("Αποθήκευση", "Save"),
    "ask.save.no": ("Χωρίς αποθήκευση", "Don't save"),
    "ask.save.cancel": ("Άκυρο", "Cancel"),
    "ask.resume.title": ("Συνέχεια;", "Continue?"),
    "ask.resume.text": ("Θέλεις να συνεχίσεις από εκεί που έμεινες την προηγούμενη φορά;\n\n{detail}",
                        "Do you want to continue where you left off last time?\n\n{detail}"),
    "ask.resume.yes": ("Συνέχεια", "Continue"),
    "ask.resume.no": ("Νέο έργο", "New project"),
    "ask.drop.title": ("Πού να μπει αυτό το αρχείο;", "Where should this file go?"),
    "ask.drop.text": ("«{name}»", "“{name}”"),
    "ask.drop.video": ("Ως βίντεο", "As video"),
    "ask.drop.dub": ("Ως μεταγλώττιση", "As dub"),
    "ask.missing.title": ("Δεν βρέθηκε αρχείο", "File not found"),
    "ask.missing.text": ("Δεν βρέθηκε το αρχείο:\n{path}\n\nΘέλεις να το εντοπίσεις;",
                         "The file was not found:\n{path}\n\nDo you want to locate it?"),
    "ask.missing.locate": ("Εντοπισμός…", "Locate…"),
    "ask.missing.skip": ("Παράλειψη", "Skip"),
    "lang.restart": ("", ""),

    # player / waveform (reused widgets)
    "wf.video_ref": ("ΒΙΝΤΕΟ (αναφορά)", "VIDEO (reference)"),
    # Tools → Batch audio conversion
    "act.convert": ("Μαζική μετατροπή ήχου…", "Batch audio conversion…"),
    "conv.title": ("Μαζική μετατροπή ήχου", "Batch audio conversion"),
    "conv.col.file": ("Αρχείο", "File"),
    "conv.col.status": ("Κατάσταση", "Status"),
    "conv.add": ("Προσθήκη αρχείων…", "Add files…"),
    "conv.add_dir": ("Προσθήκη φακέλου…", "Add folder…"),
    "conv.remove": ("Αφαίρεση", "Remove"),
    "conv.output": ("Έξοδος", "Output"),
    "conv.with_picture": ("Με την εικόνα", "With the picture"),
    "conv.audio_only": ("Μόνο ήχος (MKA)", "Audio only (MKA)"),
    "conv.bitrate.auto": ("ίδια ποιότητα με το αρχικό (υπολογίζεται)", "same quality as the source (computed)"),
    "conv.lang": ("Μετατροπή κομματιών", "Convert tracks"),
    "conv.lang.all": ("Όλα τα κομμάτια", "All tracks"),
    "conv.lang.hint": ("Με την εικόνα, τα κομμάτια στις άλλες γλώσσες μένουν όπως είναι.",
                       "With the picture, the tracks in other languages stay as they are."),
    "conv.advanced": ("Προχωρημένα", "Advanced"),
    "conv.current": ("Τρέχον αρχείο", "Current file"),
    "conv.total": ("Σύνολο", "Total"),
    "conv.keep": ("Κράτα και το αρχικό κάθε κομματιού που μετατρέπεται", "Also keep the original of each converted track"),
    "conv.keeps": (" + το αρχικό", " + the original"),
    "conv.ch": ("Κανάλια", "Channels"),
    "conv.ch.hint": ("Κομμάτια με λιγότερα κανάλια κρατούν τα δικά τους.", "Tracks with fewer channels keep their own."),
    "conv.stays": ("μένει ως έχει", "stays as it is"),
    "conv.left_out": ("δεν μπαίνει", "left out"),
    "conv.out": ("Αποθήκευση", "Save to"),
    "conv.out.next_to": ("Δίπλα στο αρχικό αρχείο", "Next to the source file"),
    "conv.start": ("Μετατροπή", "Convert"),
    "conv.copy": ("ήδη {c}: αντιγραφή", "already {c}: copied"),
    "conv.no_track": ("κανένα κομμάτι σε αυτή τη γλώσσα: παραλείπεται", "no track in this language: skipped"),
    "conv.ask_stop.title": ("Η μετατροπή δεν έχει τελειώσει", "The conversion hasn't finished"),
    "conv.ask_stop.text": ("Αν κλείσεις τώρα, η μετατροπή σταματά και το μισό αρχείο σβήνεται.",
                           "If you close now the conversion stops and the unfinished file is deleted."),
    "conv.ask_stop.keep": ("Συνέχεια μετατροπής", "Keep converting"),
    # Tools → Export queue
    "act.queue": ("Ουρά εξαγωγών…", "Export queue…"),
    "queue.title": ("Ουρά εξαγωγών", "Export queue"),
    "queue.col.project": ("Έργο", "Project"),
    "queue.add": ("Προσθήκη έργων…", "Add projects…"),
    "queue.add_open": ("Προσθήκη του ανοιχτού", "Add the open one"),
    "queue.start": ("Εξαγωγή όλων", "Export all"),
    "queue.skipped": (" · Παραλείφθηκαν: {n}", " · Skipped: {n}"),
    "err.one_export": ("Τρέχει ήδη μια εξαγωγή. Περίμενε να τελειώσει ή σταμάτησέ την.",
                       "Another export is running. Wait for it to finish, or stop it."),
    "queue.missing": ("{kind}: δεν βρέθηκε το αρχείο ({path})", "{kind}: file not found ({path})"),
    "queue.unreadable": ("Το βίντεο ή η μεταγλώττιση δεν διαβάζεται: ίσως είναι χαλασμένο.",
                         "The video or the dub can't be read: it may be damaged."),
    "queue.ask_stop.text": ("Αν κλείσεις τώρα, η ουρά σταματά και το μισό αρχείο σβήνεται.",
                            "If you close now the queue stops and the unfinished file is deleted."),
    "conv.summary": ("Έγιναν: {ok} · Απέτυχαν: {failed}", "Done: {ok} · Failed: {failed}"),
}


class _Lang(QObject):
    changed = Signal(str)

    def __init__(self):
        super().__init__()
        default = "el" if QLocale.system().language() == QLocale.Language.Greek else "en"
        self.code = str(QSettings("Synchron", "Synchron").value("language", default))
        if self.code not in LANGS:
            self.code = default

    def set(self, code: str) -> None:
        if code in LANGS and code != self.code:
            self.code = code
            QSettings("Synchron", "Synchron").setValue("language", code)
            self.changed.emit(code)


lang = _Lang()


def tr(key: str, **kw) -> str:
    pair = T.get(key)
    if pair is None:
        return key
    s = pair[0] if lang.code == "el" else pair[1]
    return s.format(**kw) if kw else s


def keys(text: str) -> str:
    """Show Mac key symbols on the Mac, Ctrl/Shift elsewhere."""
    if IS_MAC:
        return text
    return text.replace("⌘", "Ctrl+").replace("⇧", "Shift+")


# --- texts of the preview player and waveform widgets (synchron.gui) ---------------------------
# Written in English in those widgets and passed through ui_text(); the classic UI stays English.
UI_EL = {
    "VIDEO (reference)": "ΒΙΝΤΕΟ (αναφορά)",
    "VIDEO (no audio)": "ΒΙΝΤΕΟ (χωρίς ήχο)",
    "Loading waveform": "Φόρτωση κυματομορφής",
    "DUB": "ΜΕΤΑΓΛΩΤΤΙΣΗ",
    "tempo": "ταχύτητα",
    "end drift": "διόρθωση στο τέλος",
    "Zoom:": "Ζουμ:",
    "Reset": "Επαναφορά",
    "Toggle video audio on/off": "Ήχος βίντεο ναι/όχι στην προεπισκόπηση",
    "Louder / quieter, only here: the export doesn't change": "Πιο δυνατά / πιο σιγά, μόνο εδώ: η εξαγωγή δεν αλλάζει",
    "Toggle dub audio on/off": "Ήχος μεταγλώττισης ναι/όχι στην προεπισκόπηση",
    "Video": "Βίντεο",
    "Dub": "Μεταγλ.",
    "Play": "▶  Αναπαραγωγή",
    "Pause": "⏸  Παύση",
    "Preview tempo is applied without pitch correction — export preserves pitch.":
        "Στην προεπισκόπηση η ταχύτητα αλλάζει χωρίς διόρθωση τόνου — η εξαγωγή διατηρεί τον τόνο.",
}
_ui_lang = {"code": None}      # None = follow ``lang``; "en" = always English (classic UI)


def use_english_widgets() -> None:
    """Keep the shared widgets in English (the classic UI is English-only)."""
    _ui_lang["code"] = "en"


def ui_text(text: str) -> str:
    code = _ui_lang["code"] or lang.code
    return UI_EL.get(text, text) if code == "el" else text


def relabel(root) -> None:
    """Re-translate the texts of already-built player / waveform widgets after a language change."""
    from PySide6.QtWidgets import QAbstractButton, QLabel, QWidget
    reverse = {}
    for en, el in UI_EL.items():
        reverse[en] = en
        reverse[el] = en
    for w in [root] + root.findChildren(QWidget):
        if isinstance(w, (QAbstractButton, QLabel)):
            t = w.text()
            icon = t[:2] if t[:2] in ("🔇 ", "🔊 ") else ""
            core = t[len(icon):]
            if core in reverse:
                w.setText(icon + ui_text(reverse[core]))
        tip = w.toolTip()
        if tip in reverse:
            w.setToolTip(ui_text(reverse[tip]))
        w.update()
