"""Bilingual help / about dialog."""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QDialog, QDialogButtonBox, QTabWidget, QTextBrowser, QVBoxLayout

from synchron.updater import CURRENT_VERSION as VERSION
from synchron.i18n import IS_MAC, lang, keys


GUIDE_EL = """
<h2>Γρήγορος οδηγός</h2>
<ol>
<li><b>Αρχεία.</b> Σύρε πάνω στο παράθυρο το βίντεο και τη μεταγλώττιση (ή πάτα
<i>Επιλογή…</i>). Η μεταγλώττιση μπορεί να είναι αρχείο ήχου (MP3, AC3, AAC, FLAC, WAV…) ή
και βίντεο (MP4, MKV…) — χρησιμοποιείται το πρώτο κανάλι ήχου του.</li>
<li><b>Μετατόπιση.</b> Ταίριαξε τις κορυφές της κάτω κυματομορφής (μεταγλώττιση) με της πάνω
(βίντεο): σύρε την κάτω κυματομορφή, ή χρησιμοποίησε τα κουμπιά / τα βελάκια.
<b>Θετικό</b> = η μεταγλώττιση ξεκινά αργότερα, <b>αρνητικό</b> = νωρίτερα.
Το <i>Ταίριασμα των ενάρξεων</i> βάζει μαζί τον πρώτο ήχο των δύο, και το <i>Κλείδωμα της έναρξης</i> τα κρατά
ταιριασμένα όταν αλλάζεις fps ή ταχύτητα.</li>
<li><b>Ταχύτητα / fps.</b> Αν στην αρχή ταιριάζει αλλά σιγά σιγά «φεύγει», η μεταγλώττιση φτιάχτηκε
για άλλο fps (συνήθως 25 αντί για 23.976). Ενεργοποίησε τη διόρθωση και διάλεξε τα fps — ή πάτα
<i>Εφαρμογή</i> στην πρόταση που εμφανίζεται όταν το πρόγραμμα το καταλάβει μόνο του.</li>
<li><b>Έλεγχος.</b> Πάτα αναπαραγωγή (ή Space) και άκου σε 2–3 σημεία: αρχή, μέση, τέλος.</li>
<li><b>Εξαγωγή.</b> Πάτα <i>Εξαγωγή…</i>, διάλεξε μορφή και όνομα — έτοιμο. Το αρχικό βίντεο δεν αλλάζει.
Το βέλος δίπλα σώζει μόνο τον ήχο της μεταγλώττισης (WAV, MP3 ή MKA).</li>
</ol>

<h3>Προεπισκόπηση</h3>
<p>Ο ήχος της προεπισκόπησης ετοιμάζεται στο παρασκήνιο μετά από κάθε αλλαγή ταχύτητας ή κοψιμάτων
(λίγα δευτερόλεπτα). Αν με Bluetooth / AirPods ο ήχος ακούγεται λίγο μετά την εικόνα, ρύθμισε την
<b>Καθυστέρηση ηχείων / ακουστικών</b> (Μετατόπιση → Προεπισκόπηση) — δεν επηρεάζει την εξαγωγή.
Για ακρίβεια καρέ, εμπιστεύσου την κυματομορφή.</p>

<h3>Αναίρεση / Επανάληψη</h3>
<p><b>⌘Z</b> αναιρεί και <b>⌘⇧Z</b> επαναλαμβάνει κάθε αλλαγή σε μετατόπιση, fps, ταχύτητα και
κοψίματα (και από το μενού <i>Επεξεργασία</i> ή τα βελάκια στη γραμμή εργαλείων). Γρήγορες
διαδοχικές αλλαγές — π.χ. ένα σύρσιμο της κυματομορφής — μετράνε ως ένα βήμα.</p>

<h3>Έργα — συνέχεια από εκεί που έμεινες</h3>
<p><b>Αποθήκευση</b> (⌘S) σώζει τα πάντα σε ένα αρχείο <code>.synchronproj</code>: αρχεία, μετατόπιση,
fps, ρυθμίσεις εξαγωγής. Το ανοίγεις με <b>Άνοιγμα</b> (⌘O) ή από τα <i>Πρόσφατα έργα</i>.<br>
Επιπλέον το πρόγραμμα κρατάει <b>αυτόματα</b> τη δουλειά σου: την επόμενη φορά που θα το ανοίξεις
θα σε ρωτήσει αν θέλεις να συνεχίσεις από εκεί που έμεινες.</p>
<p><b>Πρότυπο ρυθμίσεων</b> (μενού Αρχείο): σώζει μόνο τις ρυθμίσεις, χωρίς αρχεία — ιδανικό για
σειρές όπου όλα τα επεισόδια θέλουν την ίδια μετατόπιση/fps.</p>

<h3>Εξαγωγή — οι ρυθμίσεις</h3>
<p>Εμφανίζονται όταν πατάς <i>Εξαγωγή…</i> και μένουν ίδιες για τις επόμενες εξαγωγές. Ένα αποθηκευμένο έργο κρατά τις
δικές του.</p>
<ul>
<li><b>Ίδιος με τη μεταγλώττιση (αυτόματα)</b>: αναγνωρίζει codec, bitrate και (για AAC) προφίλ.
Αν αλλάζει μόνο η μετατόπιση, ο ήχος <b>αντιγράφεται αυτούσιος</b>· αν αλλάζει η ταχύτητα,
ξαναγράφεται με τον ίδιο codec και bitrate.</li>
<li><b>Συγκεκριμένος codec</b>: AAC (Apple CoreAudio στο Mac, Windows Media Foundation στα Windows, ή FFmpeg), HE-AAC, HE-AAC v2, AAC-LD/ELD,
E-AC3, AC3, TrueHD, DTS, MP3, MP2, Opus, Vorbis, FLAC, ALAC, WavPack, TTA, PCM.</li>
<li><b>Αν αλλάζει μόνο η μετατόπιση: αντιγραφή</b> (ενεργό από προεπιλογή): όποιον codec κι αν
διαλέξεις, όταν αλλάζεις μόνο τα ms ο ήχος δεν ξαναγράφεται — όπως το delay στο MKVToolNix.
Με αρνητική μετατόπιση η ακρίβεια είναι ένα «κομμάτι» ήχου (20–30 ms, κάτω από ένα καρέ).</li>
<li>Η γκρι γραμμή κάτω από τις επιλογές λέει πάντα τι ακριβώς θα γίνει. Πορτοκαλί προειδοποίηση =
λίγα προγράμματα το παίζουν σε MP4· κόκκινη = δεν γίνεται σε MP4, διάλεξε MKV.</li>
<li><b>MP4</b> παίζει παντού· <b>MKV</b> δέχεται οποιονδήποτε ήχο. Μόνο η συγχρονισμένη
μεταγλώττιση, από το βέλος: <b>WAV</b>, <b>MP3</b>, ή <b>MKA</b> με όποιον codec θέλεις (με μετατόπιση ο ήχος
ξαναγράφεται).</li>
<li><b>Κράτα και τον αρχικό ήχο</b>: το νέο αρχείο έχει 2 κανάλια ήχου, αλλάζεις από τον player.</li>
<li><b>Ακόμη</b>: bitrate (κενό = ίδια ποιότητα με τη μεταγλώττιση), επανακωδικοποίηση βίντεο (κανονικά
το βίντεο αντιγράφεται χωρίς απώλεια), επιτάχυνση υλικού (VideoToolbox), ποιότητα CRF.</li>
</ul>

<h3>Κοψίματα (παύσεις)</h3>
<p>Αν το βίντεο έχει μαύρες οθόνες / παύσεις που δεν έχει η μεταγλώττιση: πάτα
<b>🔍 Εντοπισμός μαύρων οθονών</b> και <b>Προσθήκη ως κοψίματα</b> — η μεταγλώττιση κόβεται εκεί και
το υπόλοιπο μετακινείται όσο κρατάει η παύση. Ή κόψε χειροκίνητα στη θέση αναπαραγωγής με
<b>✂ Κόψιμο εδώ</b> (πλήκτρο C) και γράψε το κενό. Αρνητικό κενό αφαιρεί ήχο. Με κοψίματα ο ήχος
ξαναγράφεται (στον ίδιο codec στο «αυτόματα»).</p>
<p>Αν και η μεταγλώττιση είναι βίντεο (π.χ. εγγραφή από την τηλεόραση), η <b>Σύγκριση σκηνών</b> συγκρίνει τις
εικόνες και βρίσκει ταχύτητα, μετατόπιση και τις σκηνές που υπάρχουν μόνο στο ένα. Σημεία με ⚠ έχουν άλλη ταχύτητα
από το υπόλοιπο και δεν διορθώνονται πλήρως. Κλικ σε μια διαφορά δείχνει και τις δύο σκηνές. Με τα κουτάκια
διαλέγεις ποιες θα κοπούν, ή όλες μαζί. Η λίστα μένει και μετά την εφαρμογή, για να διαλέξεις κι άλλες.</p>
<p>Η <b>Σύγκριση ήχου</b> βρίσκει τα ίδια από τη μουσική και τα εφέ, που είναι συνήθως κοινά σε κάθε γλώσσα. Δουλεύει
και όταν η μεταγλώττιση είναι μόνο ήχος, και βρίσκει μετατοπίσεις από 0,04 s. Αν οι δύο ήχοι έχουν λίγα κοινά, το λέει
αντί να μαντέψει.</p>
<p>Ο <b>Αυτόματος συγχρονισμός</b> ενώνει τα δύο: ξεκινά με τον ήχο και, όπου αυτός δεν φτάνει, συγκρίνει και τις
σκηνές, αν η μεταγλώττιση είναι βίντεο. Στο τέλος γράφει πόσο βασίστηκε στο καθένα.</p>
<p>Η <b>Εικόνα της μεταγλώττισης</b> (κάτω από το βίντεο) δείχνει το βίντεό της πάνω δεξιά. Κλικ πάνω του το βάζει
διάφανο μπροστά από το αρχικό, με όση <b>αδιαφάνεια</b> ορίσεις· ξανά κλικ το επιστρέφει στη γωνία.</p>

<h3>Κυματομορφή = timeline</h3>
<ul>
<li><b>Κλικ</b> οπουδήποτε: η αναπαραγωγή πηγαίνει εκεί — πάτα Space για να παίξει από εκεί.</li>
<li><b>Σύρσιμο στην πάνω λωρίδα</b> (βίντεο): κύλιση στον χρόνο.</li>
<li><b>Σύρσιμο στην κάτω λωρίδα</b> (μεταγλώττιση): αλλαγή μετατόπισης — εκτός αν είναι πατημένο το
<b>Κλείδωμα από το ποντίκι</b> (πλήκτρο L), οπότε το ποντίκι δεν αλλάζει τη μετατόπιση.</li>
<li>Με κοψίματα, η μεταγλώττιση είναι χωρισμένη σε <b>κομμάτια</b>. Σύρε ένα για να μετακινηθεί μόνο αυτό· με
<b>⌥ Option</b>, μαζί με όλα τα επόμενα· δίπλα στα κομμάτια, όλη η μεταγλώττιση. <b>Δεξί κλικ</b> ή <b>Delete</b>:
διαγραφή κομματιού (τα άλλα μένουν στη θέση τους), επαναφορά, ένωση με το προηγούμενο.</li>
<li>Οι <b>πορτοκαλί ρίγες</b> δείχνουν πού ένα κομμάτι πέφτει πάνω στο επόμενο και για πόσα δευτερόλεπτα. Εκεί ακούγεται
το προηγούμενο και η αρχή του επόμενου δεν ακούγεται.</li>
<li><b>Ροδέλα</b>: ζουμ · <b>⇧ + ροδέλα</b> ή οριζόντια κύλιση στο trackpad: αριστερά / δεξιά ·
κουμπί <b>Επαναφορά</b>: επαναφορά ζουμ.</li>
<li>Κατά την αναπαραγωγή η προβολή ακολουθεί αυτόματα.</li>
<li>Τα κουμπιά ήχου κάτω από την κυματομορφή ανοίγουν/κλείνουν τον ήχο βίντεο και μεταγλώττισης στην προεπισκόπηση.</li>
</ul>
"""

GUIDE_EN = """
<h2>Quick guide</h2>
<ol>
<li><b>Files.</b> Drag the video and the dub onto the window (or press <i>Choose…</i>).
The dub can be an audio file (MP3, AC3, AAC, FLAC, WAV…) or a video file (MP4, MKV…) — its first
audio track is used.</li>
<li><b>Offset.</b> Line up the peaks of the lower waveform (dub) with the upper one (video): drag the
lower waveform, or use the buttons / arrow keys. <b>Positive</b> = the dub starts later,
<b>negative</b> = earlier. <i>Match the starts</i> puts the first sound of the two together, and
<i>Lock the start</i> keeps them so when you change the fps or the speed.</li>
<li><b>Speed / fps.</b> If it matches at the start but drifts more and more, the dub was made for a
different fps (usually 25 instead of 23.976). Turn on the correction and pick the fps — or press
<i>Apply</i> on the suggestion that appears when the program detects it.</li>
<li><b>Check.</b> Press play (or Space) and listen at 2–3 points: start, middle, end.</li>
<li><b>Export.</b> Press <i>Export…</i>, choose the format and a name — done. The original video is not changed.
The arrow next to it saves only the dub's sound (WAV, MP3 or MKA).</li>
</ol>

<h3>Preview</h3>
<p>The preview audio is prepared in the background after every speed or cut change (a few seconds). If
with Bluetooth / AirPods the sound is heard slightly after the picture, set the <b>Speaker / headphone delay</b>
(Offset → Preview) — it does not affect the export. For frame accuracy, trust the waveform.</p>

<h3>Undo / Redo</h3>
<p><b>⌘Z</b> undoes and <b>⌘⇧Z</b> redoes every change to the offset, fps, speed and cuts
(also from the <i>Edit</i> menu or the arrows in the toolbar). Quick successive changes — e.g. one drag of
the waveform — count as one step.</p>

<h3>Projects — continue where you left off</h3>
<p><b>Save</b> (⌘S) stores everything in a <code>.synchronproj</code> file: files, offset, fps,
export settings. Open it with <b>Open</b> (⌘O) or from <i>Recent projects</i>.<br>
The program also keeps your work <b>automatically</b>: next time you open it, it asks whether to
continue where you left off.</p>
<p><b>Settings preset</b> (File menu): stores only the settings, without files — ideal for a series
where every episode needs the same offset/fps.</p>

<h3>Export — the settings</h3>
<p>They appear when you press <i>Export…</i> and stay the same for the next exports. A saved project keeps its own.</p>
<ul>
<li><b>Same as dub (auto)</b>: detects codec, bitrate and (for AAC) profile. If only the offset
changes, the audio is <b>copied untouched</b>; if the speed changes, it is re-encoded with the same
codec and bitrate.</li>
<li><b>A specific codec</b>: AAC (Apple CoreAudio on Mac, Windows Media Foundation on Windows, or FFmpeg), HE-AAC, HE-AAC v2, AAC-LD/ELD, E-AC3,
AC3, TrueHD, DTS, MP3, MP2, Opus, Vorbis, FLAC, ALAC, WavPack, TTA, PCM.</li>
<li><b>If only the offset changes: copy</b> (on by default): whatever codec you choose, when only the
ms change the audio is not re-encoded — like a delay in MKVToolNix. With a negative offset the
precision is one audio frame (20–30 ms, below one video frame).</li>
<li>The grey line under the options always says exactly what will happen. Orange warning = few
players play it in MP4; red = not possible in MP4, choose MKV.</li>
<li><b>MP4</b> plays everywhere; <b>MKV</b> takes any audio. Only the synced dub, from the arrow: <b>WAV</b>,
<b>MP3</b>, or <b>MKA</b> with any codec (with an offset the audio is re-encoded).</li>
<li><b>Keep the original audio</b>: the new file has 2 audio tracks; switch in your player.</li>
<li><b>Also</b>: bitrate (empty = the same quality as the dub), video re-encoding (normally the video is
copied losslessly), hardware acceleration (VideoToolbox), CRF quality.</li>
</ul>

<h3>Cuts (pauses)</h3>
<p>If the video has black screens / pauses the dub does not have: press <b>🔍 Find black screens</b> and
<b>Add as cuts</b> — the dub is cut there and the rest moves by the length of the pause. Or cut manually at the
playhead with <b>✂ Cut here</b> (key C) and type the gap. A negative gap removes audio. With cuts the audio is
re-encoded (same codec with “auto”).</p>
<p>If the dub is a video too (e.g. a TV recording), <b>Compare scenes</b> compares the pictures and finds the speed,
the offset and the scenes that only one of them has. Parts marked ⚠ have another speed than the rest and can't be
fully corrected. Click a difference to see both scenes. The tick boxes choose which ones are cut, or all of them.
The list stays after applying, so you can choose others.</p>
<p><b>Compare sound</b> finds the same from the music and the effects, which are usually shared by every language. It
also works when the dub is only audio, and finds shifts from 0.04 s. If the two sounds share too little, it says so
instead of guessing.</p>
<p><b>Automatic sync</b> joins the two: it starts with the sound and, where that isn't enough, compares the scenes too,
if the dub is a video. At the end it says how much it relied on each.</p>
<p><b>Show the dub's video</b> (under the video) shows its picture at the top right. Click it to lay it see-through
over the original, with the <b>opacity</b> you set; click again to put it back in the corner.</p>

<h3>Waveform = timeline</h3>
<ul>
<li><b>Click</b> anywhere: the playhead goes there — press Space to play from there.</li>
<li><b>Drag in the top lane</b> (video): scrub through time.</li>
<li><b>Drag in the bottom lane</b> (dub): change the offset — unless <b>Lock against the mouse</b> is on (key L), then the
mouse does not change the offset.</li>
<li>With cuts, the dub is split into <b>parts</b>. Drag one to move only that part; with <b>⌥ Option</b>, everything
after it too; beside the parts, the whole dub. <b>Right click</b> or <b>Delete</b>: delete a part (the others stay where
they are), bring it back, join it with the previous one.</li>
<li><b>Orange stripes</b> show where a part lies over the next one, and for how many seconds. The earlier part is heard
there, and the beginning of the later one isn't.</li>
<li><b>Wheel</b>: zoom · <b>⇧ + wheel</b> or sideways trackpad scroll: left / right ·
<b>Reset</b> button: reset zoom.</li>
<li>While playing, the view follows the playhead.</li>
<li>The sound buttons under the waveform turn the video / dub audio on and off in the preview.</li>
</ul>
"""

KEYS = [
    ("⌘N", "Νέο έργο", "New project"),
    ("⌘O", "Άνοιγμα έργου", "Open project"),
    ("⌘S", "Αποθήκευση έργου", "Save project"),
    ("⌘⇧S", "Αποθήκευση ως…", "Save as…"),
    ("⌘1", "Επιλογή βίντεο", "Choose video"),
    ("⌘2", "Επιλογή μεταγλώττισης", "Choose dub"),
    ("⌘E", "Εξαγωγή", "Export"),
    ("⌘⇧E", "Εξαγωγή μόνο του ήχου", "Export only the sound"),
    ("⌘Z", "Αναίρεση", "Undo"),
    ("⌘⇧Z", "Επανάληψη", "Redo"),
    ("Space", "Αναπαραγωγή / παύση", "Play / pause"),
    ("← / →", "Μετατόπιση −/+ 100 ms", "Offset −/+ 100 ms"),
    ("⌘← / ⌘→", "Μετατόπιση −/+ 1 δευτερόλεπτο", "Offset −/+ 1 second"),
    ("⇧← / ⇧→", "Μετατόπιση −/+ 1 καρέ", "Offset −/+ 1 frame"),
    ("Κλικ / Click", "Μετάβαση σε εκείνο το σημείο", "Go to that point"),
    ("C", "Κόψιμο μεταγλώττισης στη θέση αναπαραγωγής", "Cut the dub at the playhead"),
    ("L", "Κλείδωμα / ξεκλείδωμα μετατόπισης για το ποντίκι", "Lock / unlock the offset against the mouse"),
    ("Σύρσιμο / Drag", "Με κοψίματα: μετακίνηση ενός κομματιού", "With cuts: move one part"),
    ("⌥ + σύρσιμο / drag", "Μαζί με όλα τα επόμενα κομμάτια", "Everything after it too"),
    ("Delete", "Διαγραφή του επιλεγμένου κομματιού", "Delete the chosen part"),
    ("⇧ + ροδέλα / wheel", "Αριστερά / δεξιά στο timeline", "Left / right on the timeline"),
    ("⌘?", "Βοήθεια", "Help"),
]


# Changelog — newest first: (version, [(Greek, English), ...]). Add an entry here with every change.
CHANGELOG = [
    ("next", [
        ("<b>Σύγκριση ήχου</b>: βρίσκει ταχύτητα, μετατόπιση και κοψίματα από τη μουσική και τα εφέ, και όταν η "
         "μεταγλώττιση είναι μόνο ήχος.",
         "<b>Compare sound</b>: finds the speed, the offset and the cuts from the music and the effects, also when the "
         "dub is only audio."),
        ("<b>Αυτόματος συγχρονισμός</b>: συγκρίνει τον ήχο και, όπου δεν φτάνει, και τις σκηνές.",
         "<b>Automatic sync</b>: compares the sound and, where that is not enough, the scenes too."),
        ("Εργαλεία → <b>Μαζική μετατροπή ήχου</b>: πολλά αρχεία σε άλλον codec, με την εικόνα ή μόνο ο ήχος.",
         "Tools → <b>Batch audio conversion</b>: many files to another codec, with the picture or audio only."),
        ("Εργαλεία → <b>Ουρά εξαγωγών</b>: πολλά έργα εξάγονται το ένα μετά το άλλο, με τις ρυθμίσεις του το καθένα.",
         "Tools → <b>Export queue</b>: many projects are exported one after the other, each with its own settings."),
        ("Βοήθεια → <b>Άνοιγμα φακέλου καταγραφής</b>: το <code>synchron.log</code> γράφει πλέον και τα απρόσμενα "
         "σφάλματα και τις εκδόσεις, για όταν αναφέρεις ένα πρόβλημα. Δεν στέλνεται τίποτα αυτόματα.",
         "Help → <b>Open log folder</b>: <code>synchron.log</code> now also has the unexpected errors and the "
         "versions, for when you report a problem. Nothing is sent automatically."),
    ]),
    ("2.3.5", [
        ("<b>Εξαγωγή</b>: η μεταγλώττιση ακούγεται και όταν το πρώτο κομμάτι της είναι διαγραμμένο και αλλάζει η "
         "ταχύτητα ή η μετατόπιση. Στην 2.3.4 το αρχείο μπορεί να μην είχε καθόλου μεταγλώττιση.",
         "<b>Export</b>: the dub is heard also when its first part is deleted and the speed or the offset changes. In "
         "2.3.4 the file could have no dub at all."),
        ("Ένα <b>MP4 με υπότιτλους</b>, ή μια εγγραφή από την τηλεόραση με teletext, εξάγεται και σε MKV.",
         "An <b>MP4 with subtitles</b>, or a TV recording with teletext, can be exported to MKV too."),
        ("<b>Αρχεία TS και VOB</b>: η μεταγλώττιση μένει συγχρονισμένη και όταν ο ήχος και η εικόνα δεν ξεκινούν μαζί.",
         "<b>TS and VOB files</b>: the dub stays in sync also when the sound and the picture don't start together."),
        ("<b>Επιτάχυνση υλικού</b>: το «auto» βρίσκει και τις κάρτες γραφικών της AMD και της Intel.",
         "<b>Hardware acceleration</b>: \"auto\" finds AMD and Intel graphics cards too."),
        ("Η <b>κυματομορφή</b> σχεδιάζεται πιο γρήγορα, και το παράθυρο δεν κολλάει όσο παίζει μια μεγάλη ταινία.",
         "The <b>waveform</b> is drawn faster, and the window doesn't stutter while a long film plays."),
        ("<b>Πιο εύκολα χειριστήρια</b>: διπλό κλικ επαναφέρει την ένταση και την αδιαφάνεια, Shift + βελάκια αλλάζουν "
         "τη μετατόπιση κατά 10 ms, και το Space παίζει μετά από κλικ στην κυματομορφή.",
         "<b>Easier controls</b>: a double click resets the volume and the opacity, Shift + arrows change the offset "
         "by 10 ms, and Space plays after a click on the waveform."),
    ]),
    ("2.3.4", [
        ("Η <b>εξαγωγή με κοψίματα</b> είναι πιο γρήγορη, δεν χρειάζεται πια μεγάλο προσωρινό αρχείο, και η μπάρα "
         "προχωρά από την αρχή.",
         "<b>Exporting with cuts</b> is faster, no longer needs a large temporary file, and the bar moves from the "
         "beginning."),
    ]),
    ("2.3.3", [
        ("Η <b>εξαγωγή</b> παίρνει την ταινία και όταν το εξώφυλλο είναι αποθηκευμένο πριν από αυτήν στο αρχείο.",
         "The <b>export</b> takes the film, also when the file has its cover art stored before it."),
        ("<b>Επανακωδικοποίηση βίντεο</b>: δουλεύει και με βίντεο που έχουν μονό πλάτος ή ύψος, όπως κάποιες "
         "καταγραφές οθόνης.",
         "<b>Re-encode video</b> also works with videos that have an odd width or height, like some screen "
         "recordings."),
        ("Αν μια <b>προεπιλογή</b> δεν μπορεί να αποθηκευτεί, εμφανίζεται μήνυμα. Αν αποτύχει το <b>Αποθήκευση ως</b>, "
         "το έργο μένει στο αρχείο που είχε.",
         "If a <b>preset</b> can't be saved, a message says so. If <b>Save as</b> fails, the project stays with the "
         "file that it had."),
        ("Αν μια <b>αποθήκευση έργου</b> αποτύχει, π.χ. επειδή γέμισε ο δίσκος, το έργο που υπήρχε δεν χάνεται.",
         "If <b>saving a project</b> fails, e.g. because the disk is full, the project that was there is not lost."),
        ("Μια <b>εξαγωγή</b> που αποτυγχάνει ή σταματά δεν αφήνει μισό αρχείο, και δεν χάνεται η παλιά με το ίδιο "
         "όνομα.",
         "An <b>export</b> that fails or is stopped leaves no broken file, and an older one with the same name is "
         "not lost."),
        ("Όταν αλλάζεις αρχείο πριν φορτώσει η <b>κυματομορφή</b>, η νέα είναι έτοιμη πιο γρήγορα.",
         "When you change the file before its <b>waveform</b> has loaded, the new one is ready sooner."),
    ]),
    ("2.3.2", [
        ("Η <b>εικόνα της μεταγλώττισης</b> δεν γεμίζει πια τη μνήμη όταν πηγαίνεις γρήγορα από σημείο σε "
         "σημείο σε μεγάλο βίντεο.",
         "<b>The dub's picture</b> no longer fills the memory when you jump around quickly in a large video."),
        ("Η <b>σύγκριση σκηνών</b> είναι πιο γρήγορη, κυρίως σε βίντεο 4K στα Windows, και χρειάζεται λιγότερη "
         "μνήμη.",
         "<b>Compare scenes</b> is faster, mostly with 4K videos on Windows, and needs less memory."),
        ("Τα <b>βίντεο HDR</b> φαίνονται με τα σωστά χρώματα, όπως η εικόνα της μεταγλώττισης, και όχι πιο "
         "σκοτεινά και ξεπλυμένα.",
         "<b>HDR videos</b> are shown in the right colours, like the dub's picture, not darker and washed out."),
        ("Μεταγλωττίσεις <b>AC3</b> που κωδικοποιούνται ξανά (ταχύτητα, κοψίματα, άλλη μορφή) μένουν όσο δυνατές "
         "ήταν.",
         "<b>AC3</b> dubs that are encoded again (speed, cuts, another format) stay as loud as they were."),
        ("Μετά από πολλές αλλαγές στα <b>κοψίματα</b>, η νέα προεπισκόπηση είναι έτοιμη πολύ πιο γρήγορα.",
         "After many changes to the <b>cuts</b>, the new preview is ready much sooner."),
        ("<b>Εύρεση μαύρων οθονών</b>: τα αποτελέσματα δεν χάνονται αν κλείσεις την ενότητα, και η αναζήτηση "
         "σταματά όταν ανοίγεις άλλο βίντεο.",
         "<b>Find black screens</b>: the results stay if you close the section, and the search stops when you "
         "open another video."),
        ("Η εξαγωγή με <b>κάρτα γραφικών</b> δουλεύει και σε Mac, και η ποιότητα του βίντεο ισχύει και σε AMD "
         "και Intel.",
         "Exporting with the <b>graphics card</b> works on the Mac too, and the video quality also counts on "
         "AMD and Intel."),
        ("Ένα MP3 ή M4A με <b>εξώφυλλο</b> δεν περνιέται πια για βίντεο, και αρχείο <b>χωρίς ήχο</b> δεν γίνεται "
         "δεκτό ως μεταγλώττιση.",
         "An MP3 or M4A with <b>cover art</b> is no longer taken for a video, and a file <b>without sound</b> is not "
         "accepted as the dub."),
        ("Βίντεο <b>HEVC</b> (H.265) που αντιγράφονται σε MP4 παίζουν και σε QuickTime, iPhone, iPad και Apple TV.",
         "<b>HEVC</b> (H.265) videos copied into an MP4 also play in QuickTime and on iPhone, iPad and Apple TV."),
        ("<b>Επανακωδικοποίηση βίντεο</b>: τα βίντεο 10-bit γίνονται 8-bit, ώστε να παίζουν παντού. Τα HDR μένουν HDR, "
         "ή γίνονται SDR αν το διαλέξεις.",
         "<b>Re-encode video</b>: 10-bit videos become 8-bit, so that they play everywhere. HDR videos stay HDR, or "
         "become SDR if you choose so."),
    ]),
    ("2.3.1", [
        ("Οι <b>κυματομορφές</b> χρειάζονται πολύ λιγότερη μνήμη όταν φορτώνεις βίντεο και μεταγλώττιση.",
         "The <b>waveforms</b> need much less memory when you load a video and a dub."),
        ("<b>Κομμάτι ήχου του βίντεο</b>: όταν το βίντεο έχει πολλά, διαλέγεις με ποιο συγκρίνεται η μεταγλώττιση.",
         "<b>The video's audio track</b>: when the video has several, choose which one the dub is compared with."),
        ("<b>Ένταση</b> (dB) για το βίντεο και τη μεταγλώττιση κάτω από την κυματομορφή, για να συγκρίνονται πιο "
         "εύκολα. Η εξαγωγή δεν αλλάζει.",
         "<b>Volume</b> (dB) for the video and the dub under the waveform, to compare them more easily. The export "
         "doesn't change."),
        ("<b>Σύγκριση σκηνών</b>: διαβάζει τα βίντεο με τον επεξεργαστή ή την κάρτα γραφικών, όποιο είναι πιο γρήγορο. "
         "Αλλάζει και από το μενού Επεξεργασία.",
         "<b>Compare scenes</b>: reads the videos with the processor or the graphics card, whichever is faster. You "
         "can also choose in the Edit menu."),
        ("<b>Ταχύτητα</b>: τα βελάκια την αλλάζουν κατά 0.0001, και με Shift κατά 0.001.",
         "<b>Speed</b>: the arrows change it by 0.0001, and with Shift by 0.001."),
        ("<b>Εικόνα της μεταγλώττισης</b>: σωστά χρώματα σε βίντεο 10-bit και HDR, και ανοίγει πιο γρήγορα.",
         "<b>The dub's video</b>: the right colours for 10-bit and HDR videos, and it opens faster."),
        ("<b>Εξαγωγή</b>: η μπάρα προχωράει κανονικά και όταν το βίντεο έχει υπότιτλους.",
         "<b>Export</b>: the bar also moves evenly when the video has subtitles."),
        ("Στο Mac οι ανοιχτές λίστες δεν κόβουν πια το κείμενό τους, και το παράθυρο με τις νέες λειτουργίες έχει "
         "κουμπί για να κλείνει.",
         "On the Mac the open drop-down lists no longer cut their text, and the new features window has a close "
         "button."),
    ]),
    ("2.3.0", [
        ("Μεταγλώττιση <b>από βίντεο με πολλά κομμάτια ήχου</b>: διαλέγεις ποιο είναι η μεταγλώττιση (αρχικά αυτό στη "
         "γλώσσα της). Πριν έπαιρνε πάντα το πρώτο.",
         "Dub <b>from a video with several audio tracks</b>: choose which one is the dub (at first, the one in its "
         "language). Before, it always took the first."),
        ("<b>Άδεια χρήσης</b>: το Synchron είναι ελεύθερο για μη εμπορική χρήση, με αναφορά στους δημιουργούς "
         "(PolyForm Noncommercial 1.0.0).",
         "<b>License</b>: Synchron is free for noncommercial use, with attribution (PolyForm Noncommercial 1.0.0)."),
        ("<b>Σύγκριση σκηνών</b>: όταν και η μεταγλώττιση είναι βίντεο, βρίσκει από τις εικόνες ταχύτητα, "
         "μετατόπιση και τις σκηνές που υπάρχουν μόνο στο ένα. Διαλέγεις ποιες θα κοπούν, ή όλες, "
         "και η λίστα μένει για να διαλέξεις κι άλλες μετά.",
         "<b>Compare scenes</b>: when the dub is a video too, finds the speed, the offset and the scenes that only "
         "one of them has, from the pictures. You choose which ones to cut, or all, and the list stays so you can "
         "choose others later."),
        ("<b>Κομμάτια</b>: κάθε κόψιμο χωρίζει την κυματομορφή σε κομμάτια που σύρονται, διαγράφονται και επανέρχονται "
         "ξεχωριστά. Όπου πέφτουν το ένα πάνω στο άλλο φαίνονται ρίγες.",
         "<b>Parts</b>: every cut splits the waveform into parts that can be moved, deleted and brought back one by "
         "one. Stripes show where they overlap."),
        ("<b>Ρυθμίσεις εξαγωγής</b>: εμφανίζονται όταν πατάς Εξαγωγή, μόνο όσες χρειάζονται, και μένουν για την "
         "επόμενη φορά.",
         "<b>Export settings</b>: they appear when you press Export, only the ones that matter, and are kept for the "
         "next time."),
        ("<b>Εξαγωγή μόνο του ήχου</b>: το βέλος δίπλα στην Εξαγωγή σώζει τη συγχρονισμένη μεταγλώττιση χωρίς το "
         "βίντεο, σε WAV, MP3 ή MKA.",
         "<b>Export only the sound</b>: the arrow next to Export saves the synced dub without the video, as WAV, MP3 "
         "or MKA."),
        ("<b>Εικόνα της μεταγλώττισης</b>: το βίντεό της στη γωνία ή διάφανο μπροστά από το αρχικό.",
         "<b>The dub's video</b>: in the corner, or see-through over the original."),
        ("<b>Νέες λειτουργίες με εικόνες</b>: μετά από κάθε ενημέρωση δείχνει βήμα βήμα τι καινούριο υπάρχει. "
         "Ανοίγει και από τη Βοήθεια.",
         "<b>New features in pictures</b>: after an update, shows what is new step by step. Also in the Help menu."),
        ("Μεγάλο όνομα αρχείου χωρίς κενά: το δεξί πάνελ δεν κόβεται πια στην άκρη και το όνομα φαίνεται ολόκληρο.",
         "A long file name without spaces no longer makes the right panel run off the edge, and all of it is shown."),
        ("Με κοψίματα, οι κάρτες στο δεξί πάνελ δεν κόβονται πια στη δεξιά άκρη.",
         "With cuts, the cards in the right panel are no longer cut off at the right edge."),
        ("Η ειδοποίηση για <b>νέα έκδοση</b> φαίνεται σε κάθε άνοιγμα, μέχρι την ενημέρωση ή την Παράλειψη.",
         "The notice of a <b>new version</b> is shown at every start, until you update or skip it."),
        ("Στο Mac οι <b>διακόπτες</b> στο δεξί πάνελ είναι πλέον στην ίδια ευθεία.",
         "On the Mac the <b>switches</b> in the right panel now line up."),
        ("Στα Windows δεν αναβοσβήνει πια ένα μαύρο παράθυρο όταν διαλέγεις αρχείο.",
         "On Windows a black window no longer flashes when you choose a file."),
        ("Το «Σχετικά με το Synchron» δείχνει και την άδεια χρήσης.", "“About Synchron” also shows the license."),
    ]),
    ("2.2.0", [
        ("<b>Νέα εμφάνιση</b>: καθαρότερο παράθυρο με κάρτες, νέα εικονίδια, διακόπτες και ομαλές μεταβάσεις. "
         "Μια κλειστή κάρτα δείχνει την τιμή της, και το κουμπί Εξαγωγής δείχνει την πρόοδο.",
         "<b>New look</b>: a cleaner window with cards, new icons, switches and smooth transitions. "
         "A closed card shows its value, and the Export button shows the progress."),
        ("Πιο καθαρά ονόματα στην <b>Ταχύτητα / fps</b>: «Fps μεταγλώττισης» και «Fps βίντεο». Τα δύο "
         "κουμπιά 25 / 23.976 αφαιρέθηκαν: διάλεξε την τιμή από τη λίστα.",
         "Clearer names in <b>Speed / fps</b>: “Dub fps” and “Video fps”. The two 25 / 23.976 buttons are gone: "
         "pick the value from the list."),
        ("Τα <b>fps της μεταγλώττισης</b> υπολογίζονται αρχικά από τη διάρκειά της σε σχέση με το βίντεο "
         "(πριν έδειχνε πάντα τα fps του βίντεο).",
         "The <b>dub's fps</b> is first estimated from its length compared to the video's "
         "(before, it always showed the video's fps)."),
        ("Σωστά <b>fps βίντεο</b> και όταν λείπουν καρέ από το αρχείο: μια ταινία 23.976 έδειχνε π.χ. 23.884 "
         "και η μεταγλώττιση έφευγε.",
         "The right <b>video fps</b> also when the file has missing frames: a 23.976 film could show e.g. 23.884 "
         "and the dub drifted."),
        ("<b>Ταίριασμα των ενάρξεων</b>: βρίσκει πού αρχίζει ο ήχος του βίντεο και της μεταγλώττισης και τα "
         "ταιριάζει. Με το <b>Κλείδωμα της έναρξης</b> μένουν ταιριασμένα όταν αλλάζεις fps ή ταχύτητα.",
         "<b>Match the starts</b>: finds where the video's and the dub's sound start and lines them up. "
         "With <b>Lock the start</b> they stay so when you change the fps or the speed."),
        ("Η κυματομορφή είναι στη σωστή θέση και για βίντεο που ο ήχος τους αρχίζει αργότερα από την εικόνα.",
         "The waveform is in the right place also for videos whose sound starts later than the picture."),
        ("<b>Σκούρα / φωτεινή εμφάνιση</b>: ακολουθεί το σύστημα ή αλλάζει με το κουμπί δίπλα στη γλώσσα "
         "(και από Προβολή → Εμφάνιση).",
         "<b>Dark / light theme</b>: follows the system, or switch it with the button next to the language "
         "(also in View → Theme)."),
        ("Νέο έργο: η προεπισκόπηση δεν παίζει πια τη μεταγλώττιση του προηγούμενου έργου.",
         "New project: the preview no longer plays the previous project's dub."),
        ("Η κυματομορφή του βίντεο και της μεταγλώττισης δείχνει <b>«Φόρτωση…»</b> όσο διαβάζεται το αρχείο.",
         "The video's and the dub's waveform show <b>“Loading…”</b> while the file is being read."),
        ("Κενό <b>bitrate</b> στην εξαγωγή = ίδια ποιότητα με τη μεταγλώττιση σε κάθε codec (π.χ. AAC 256k → AC3 448k).",
         "An empty export <b>bitrate</b> = the same quality as the dub in any codec (e.g. AAC 256k → AC3 448k)."),
        ("Στο Mac το εικονίδιο στο Dock και στην εναλλαγή εφαρμογών έχει πλέον το ίδιο μέγεθος με των άλλων "
         "εφαρμογών.",
         "On the Mac the icon in the Dock and the app switcher is now the same size as other apps' icons."),
        ("Στα Windows η Διαχείριση Εργασιών γράφει <b>Synchron</b> αντί για «Python».",
         "On Windows the Task Manager says <b>Synchron</b> instead of “Python”."),
        ("Στο Mac το μενού της εφαρμογής γράφει <b>Synchron</b> αντί για «launch.py».",
         "On the Mac the application menu says <b>Synchron</b> instead of “launch.py”."),
        ("Εξαγωγή σε <b>MKA</b>: μόνο ο ήχος της μεταγλώττισης, συγχρονισμένος, χωρίς το βίντεο.",
         "Export to <b>MKA</b>: only the dub audio, synced, without the video."),
        ("Ένα <b>κλικ στη μπάρα χρόνου</b> του βίντεο πηγαίνει εκεί (πριν έπρεπε να τη σύρεις).",
         "A <b>click on the video's time bar</b> goes there (before, you had to drag it)."),
        ("Μετάβαση σε προχωρημένο σημείο μιας ταινίας πριν φορτώσει η κυματομορφή: δεν βγάζει πια σφάλματα σχεδίασης.",
         "Jumping far into a film before its waveform has loaded no longer causes drawing errors."),
    ]),
    ("2.0.1", [
        ("Windows: η γραμμή εργασιών δείχνει το <b>εικονίδιο του Synchron</b> (όχι της Python).",
         "Windows: the taskbar shows <b>Synchron's icon</b> (not Python's)."),
    ]),
    ("2.0", [
        ("Έκδοση για <b>Mac</b> (Apple Silicon) και <b>Windows</b> — αυτόνομα πακέτα, με Python, Qt και FFmpeg μέσα.",
         "<b>Mac</b> (Apple Silicon) and <b>Windows</b> versions — self-contained, with Python, Qt and FFmpeg built in."),
        ("Νέο περιβάλλον: πτυσσόμενες ενότητες, πλήρη <b>ελληνικά / αγγλικά</b>, οθόνη έναρξης με σύρσιμο αρχείων.",
         "New interface: collapsible sections, full <b>Greek / English</b>, start screen with drag & drop."),
        ("Νέο <b>εικονίδιο</b>, καθαρό σε κάθε μέγεθος (Dock, γραμμή εργασιών, Finder / Εξερεύνηση).",
         "New <b>icon</b>, sharp at every size (Dock, taskbar, Finder / Explorer)."),
        ("<b>Έργα</b>: αποθήκευση, πρόσφατα έργα και αυτόματη συνέχεια από εκεί που έμεινες.",
         "<b>Projects</b>: save, recent projects and automatic resume where you left off."),
        ("<b>Timeline</b>: κλικ για μετάβαση, κύλιση στον χρόνο, Shift + ροδέλα αριστερά / δεξιά, η προβολή "
         "ακολουθεί την αναπαραγωγή — με καθαρή κυματομορφή σε κάθε ζουμ.",
         "<b>Timeline</b>: click to go there, scrub, Shift + wheel left / right, the view follows playback — "
         "with a sharp waveform at every zoom."),
        ("<b>Κοψίματα</b> στη μεταγλώττιση για παύσεις, με αυτόματο εντοπισμό μαύρων οθονών και ρύθμιση του κενού "
         "με ⌥ Option / Alt + σύρσιμο.",
         "<b>Cuts</b> in the dub for pauses, with automatic black-screen detection and gap adjustment with "
         "⌥ Option / Alt + drag."),
        ("Κάθε κόψιμο έχει <b>σημαία</b> στην κυματομορφή· γίνεται πράσινη όταν το ποντίκι είναι στη λίστα.",
         "Every cut has a <b>flag</b> on the waveform; it turns green with the mouse over it in the list."),
        ("Αυτόματη πρόταση <b>fps</b> όταν η μεταγλώττιση είναι ~4% πιο σύντομη (25 → 23.976).",
         "Automatic <b>fps</b> suggestion when the dub is ~4% shorter (25 → 23.976)."),
        ("<b>Επιλογή codec ήχου</b>: «ίδιος με τη μεταγλώττιση» ή συγκεκριμένος — AAC (Apple CoreAudio στο Mac, "
         "Windows Media Foundation στα Windows, FFmpeg), HE-AAC, E-AC3, AC3, DTS, TrueHD, MP3, Opus, FLAC, ALAC, "
         "PCM κ.ά. Αν κάποιος encoder αρνηθεί, χρησιμοποιείται αυτόματα εναλλακτικός.",
         "<b>Audio codec choice</b>: “same as dub” or a specific one — AAC (Apple CoreAudio on Mac, Windows Media "
         "Foundation on Windows, FFmpeg), HE-AAC, E-AC3, AC3, DTS, TrueHD, MP3, Opus, FLAC, ALAC, PCM and more. "
         "If an encoder refuses, an alternative is used automatically."),
        ("<b>Γλώσσα μεταγλώττισης</b> στο αρχείο (προεπιλογή: ελληνικά), ώστε Plex, Jellyfin και τηλεοράσεις "
         "να τη διαλέγουν σωστά.",
         "<b>Dub language</b> written in the file (default: Greek), so Plex, Jellyfin and TVs pick it correctly."),
        ("Όταν αλλάζει μόνο η μετατόπιση, ο ήχος <b>αντιγράφεται χωρίς επανακωδικοποίηση</b> (όπως το delay στο "
         "MKVToolNix).",
         "When only the offset changes, the audio is <b>copied without re-encoding</b> (like a delay in MKVToolNix)."),
        ("<b>Ταχύτητα</b> με 5 δεκαδικά· τα βελάκια αλλάζουν 0.001, με Shift 0.01.",
         "<b>Speed</b> with 5 decimals; the arrows change it by 0.001, with Shift by 0.01."),
        ("Ήχος <b>5.1 / 7.1</b>: κάθε κανάλι μένει στη θέση του· όταν ο codec δεν τα χωράει όλα, σωστό 5.1 ή "
         "stereo, με προειδοποίηση πριν την εξαγωγή.",
         "<b>5.1 / 7.1</b> audio: every channel stays in place; when a codec can't hold them all, a proper 5.1 or "
         "stereo, with a warning before export."),
        ("<b>Αλλαγή ταχύτητας</b> χωρίς Rubberband μέσα στην ίδια την εξαγωγή (χωρίς ενδιάμεσο αρχείο, "
         "σταματά με την Ακύρωση)· με Rubberband ο ήχος 24-bit μένει 24-bit.",
         "<b>Speed change</b> without Rubberband inside the export itself (no intermediate file, Cancel stops it); "
         "with Rubberband 24-bit audio stays 24-bit."),
        ("Κρατιούνται <b>όλα</b> τα κομμάτια ήχου του βίντεο και οι <b>υπότιτλοι</b> (σε MP4 ό,τι δεν χωράει "
         "μετατρέπεται αυτόματα).",
         "<b>Every</b> audio track of the video and the <b>subtitles</b> are kept (in MP4 whatever doesn't fit is "
         "converted automatically)."),
        ("<b>Καθαρό MKV</b>: χωρίς τα tags του FFmpeg· το μόνο tag είναι στη μεταγλώττιση και λέει ότι "
         "φτιάχτηκε με το Synchron.",
         "<b>Clean MKV</b>: without FFmpeg's tags; the only tag is on the dub and says it was made with "
         "Synchron."),
        ("Επανακωδικοποίηση βίντεο με την κάρτα γραφικών ή, αν δεν τα καταφέρει, αυτόματα με τον επεξεργαστή.",
         "Video re-encoding on the graphics card or, if it can't, automatically on the processor."),
        ("<b>Αναίρεση / Επανάληψη</b> και <b>κλείδωμα μετατόπισης</b> για το ποντίκι.",
         "<b>Undo / Redo</b> and an <b>offset lock</b> against the mouse."),
        ("Η προεπισκόπηση παίζει μόνο τον <b>ήχο</b> της μεταγλώττισης, ακόμα κι αν το αρχείο έχει εικόνα ή "
         "εξώφυλλο (με εξώφυλλο σε .mp4 μπορούσε να κολλάει και να γυρίζει συνέχεια στο ίδιο σημείο).",
         "The preview plays only the <b>sound</b> of the dub, even when the file has a picture or a cover (with a "
         "cover in an .mp4 it could get stuck and keep jumping back to the same spot)."),
        ("<b>Προεπισκόπηση</b> χωρίς κολλήματα, με σωστή χροιά φωνής και ρύθμιση καθυστέρησης ηχείων / ακουστικών.",
         "Stutter-free <b>preview</b> with the correct voice pitch and a speaker / headphone delay setting."),
        ("Αν ο ήχος της μεταγλώττισης σταματήσει στην προεπισκόπηση, ξαναξεκινά στη σωστή θέση, αντί να "
         "γυρίζει η εικόνα συνέχεια πίσω στο σημείο του Play.",
         "If the dub's sound stops during the preview, it starts again at the right place, instead of the picture "
         "jumping back to where Play was pressed over and over."),
        ("Η μεταγλώττιση μπορεί να είναι σχεδόν οποιοδήποτε αρχείο ήχου ή βίντεο (mp3, aac, ac3, dts, flac, wav, "
         "opus, wma, mp4, mkv…) · βήμα 0.001 στην ταχύτητα.",
         "The dub can be almost any audio or video file (mp3, aac, ac3, dts, flac, wav, opus, wma, mp4, mkv…) · "
         "0.001 speed step."),
        ("Η <b>Διατήρηση χροιάς φωνής</b> ισχύει πλέον για κάθε αλλαγή ταχύτητας (fps και χειροκίνητη): χωρίς "
         "το τικ η φωνή αλλάζει μαζί με την ταχύτητα, όπως στο PAL. Έργα που αποθηκεύτηκαν χωρίς το τικ εξάγονται "
         "πλέον με αλλαγμένη χροιά.",
         "<b>Preserve voice pitch</b> now applies to every speed change (fps and manual): unticked, the voice "
         "changes with the speed, as with PAL. Projects saved with it unticked now export with the pitch changed."),
        ("Το <b>κλείσιμο</b> της εφαρμογής δεν περιμένει πια να τελειώσει η κυματομορφή ή η προεπισκόπηση "
         "(με αρχείο 2 ωρών κολλούσε έως μισό λεπτό).",
         "<b>Closing</b> the app no longer waits for the waveform or the preview to finish (with a 2-hour file "
         "it could hang for up to half a minute)."),
        ("<b>Έλεγχος για ενημερώσεις</b>: μία φορά τη μέρα στην εκκίνηση (μια διακριτική ειδοποίηση με Λήψη / "
         "Παράλειψη) και από το μενού Βοήθεια, όπου μπορεί και να απενεργοποιηθεί.",
         "<b>Update check</b>: once a day at startup (a small notice with Download / Skip) and from the Help menu, "
         "where it can also be turned off."),
    ]),
    ("1.0", [
        ("Η αρχική εφαρμογή για Windows, από τον <b>JimChr-R4GN4R</b>.",
         "The original Windows application, by <b>JimChr-R4GN4R</b>."),
    ]),
]


def changelog_html() -> str:
    el = lang.code == "el"
    out = [f"<h2>{'Τι νέο υπάρχει' if el else 'What' + chr(39) + 's new'}</h2>"]
    for ver, items in CHANGELOG:
        title = (("Επόμενη έκδοση" if el else "Next version") if ver == "next" else f"Synchron {ver}")
        out.append(f"<h3>{title}</h3><ul>")
        out += [f"<li style='margin-bottom:4px'>{a if el else b}</li>" for a, b in items]
        out.append("</ul>")
    return "".join(out)


def _platform(html: str) -> str:
    if IS_MAC:
        return html
    html = keys(html)
    for a, b in (("AAC (Apple CoreAudio στο Mac, Windows Media Foundation στα Windows, ή FFmpeg), "
                  "HE-AAC, HE-AAC v2, AAC-LD/ELD,",
                  "AAC (Windows Media Foundation ή FFmpeg),"),
                 ("AAC (Apple CoreAudio on Mac, Windows Media Foundation on Windows, or FFmpeg), "
                  "HE-AAC, HE-AAC v2, AAC-LD/ELD,",
                  "AAC (Windows Media Foundation or FFmpeg),"),
                 ("(VideoToolbox)", "(NVENC / QSV / AMF)"),
                 ("macOS (Apple Silicon)", "Windows"), ("για Mac", "για Windows"), ("for Mac", "for Windows"),
                 ("Mac version", "Windows version"), ("Έκδοση για Mac", "Έκδοση για Windows"),
                 ("μεταφορά για macOS", "μεταφορά")):
        html = html.replace(a, b)
    return html


def keys_html() -> str:
    el = lang.code == "el"
    rows = "".join(f"<tr><td><b>{keys(k)}</b></td><td>{a if el else b}</td></tr>" for k, a, b in KEYS)
    head = ("Συντομεύσεις πληκτρολογίου" if el else "Keyboard shortcuts")
    return f"<h2>{head}</h2><table cellspacing='8'>{rows}</table>"


def about_html() -> str:
    import sys
    el = lang.code == "el"
    win = sys.platform.startswith("win")
    system = ("Windows (64-bit)" if win else "macOS (Apple Silicon)")

    def row(name, what, lic):
        return (f"<tr><td style='padding:3px 14px 3px 0'><b>{name}</b></td>"
                f"<td style='padding:3px 14px 3px 0'>{what}</td>"
                f"<td style='padding:3px 0; color:#888'>{lic}</td></tr>")

    if el:
        parts = [
            row("Python 3.14", "γλώσσα του προγράμματος", "PSF"),
            row("Qt 6 / PySide6", "παράθυρα, προεπισκόπηση βίντεο", "LGPL v3"),
            row("FFmpeg", "ανάγνωση, κωδικοποίηση και εξαγωγή ήχου / βίντεο", "GPL"),
            row("NumPy · soundfile", "κυματομορφή και επεξεργασία ήχου", "BSD"),
        ]
        return f"""
<table width='100%' cellspacing='0' cellpadding='0'><tr><td>
<p style='font-size:22pt; font-weight:bold; margin:0'>Synchron</p>
<p style='font-size:13pt; color:#888; margin:2px 0 0 0'>Συγχρονισμός μεταγλώττισης με βίντεο</p>
<p style='color:#888; margin:6px 0 0 0'>Έκδοση {VERSION} · {system}</p>
<p style='color:#888; margin:2px 0 0 0'>© 2026 · Ελεύθερο για μη εμπορική χρήση
(<a href='https://polyformproject.org/licenses/noncommercial/1.0.0'>PolyForm Noncommercial 1.0.0</a>)</p>
</td></tr></table>

<p style='margin-top:16px'>Βάζει έναν ξεχωριστό ήχο μεταγλώττισης πάνω σε ένα βίντεο και τον ταιριάζει με
ακρίβεια: <b>μετατόπιση</b>, <b>διόρθωση fps και ταχύτητας</b>, <b>κοψίματα</b> για παύσεις και μαύρες
οθόνες. Στο τέλος φτιάχνει ένα νέο αρχείο με τη μεταγλώττιση — με τον ήχο <b>αντιγραμμένο αυτούσιο</b>
όποτε γίνεται, ή <b>κωδικοποιημένο</b> στον codec που θέλεις. Το αρχικό βίντεο δεν αλλάζει ποτέ.</p>

<h3 style='margin-top:18px'>Δημιουργοί</h3>
<ul style='margin-top:4px'>
<li><b>JimChr-R4GN4R</b> — δημιουργός του Synchron: η εφαρμογή και η «μηχανή» συγχρονισμού και
εξαγωγής.</li>
<li><b>fotis16961</b> — έκδοση για Mac και Windows με νέο περιβάλλον (ελληνικά / αγγλικά, timeline, κοψίματα,
έργα, αναίρεση, επιλογή codec, 5.1 / 7.1).</li>
</ul>

<h3 style='margin-top:18px'>Περιέχει</h3>
<table cellspacing='0' cellpadding='0'>{"".join(parts)}</table>
<p style='color:#888; margin-top:14px'>Τι άλλαξε σε κάθε έκδοση: καρτέλα «Τι νέο υπάρχει».</p>
"""
    parts = [
        row("Python 3.14", "programming language", "PSF"),
        row("Qt 6 / PySide6", "windows, video preview", "LGPL v3"),
        row("FFmpeg", "reading, encoding and exporting audio / video", "GPL"),
        row("NumPy · soundfile", "waveform and audio processing", "BSD"),
    ]
    return f"""
<table width='100%' cellspacing='0' cellpadding='0'><tr><td>
<p style='font-size:22pt; font-weight:bold; margin:0'>Synchron</p>
<p style='font-size:13pt; color:#888; margin:2px 0 0 0'>Dub-to-video synchronization</p>
<p style='color:#888; margin:6px 0 0 0'>Version {VERSION} · {system}</p>
<p style='color:#888; margin:2px 0 0 0'>© 2026 · Free for noncommercial use
(<a href='https://polyformproject.org/licenses/noncommercial/1.0.0'>PolyForm Noncommercial 1.0.0</a>)</p>
</td></tr></table>

<p style='margin-top:16px'>Puts a separate dub track on a video and lines it up precisely: <b>offset</b>,
<b>fps and speed correction</b>, <b>cuts</b> for pauses and black screens. It then creates a new file with the
dub — with the audio <b>copied untouched</b> whenever possible, or <b>encoded</b> to the codec you want. The
original video is never changed.</p>

<h3 style='margin-top:18px'>Credits</h3>
<ul style='margin-top:4px'>
<li><b>JimChr-R4GN4R</b> — creator of Synchron: the application and its sync and export engine.</li>
<li><b>fotis16961</b> — Mac and Windows version with a new interface (Greek / English, timeline, cuts, projects,
undo, codec choice, 5.1 / 7.1).</li>
</ul>

<h3 style='margin-top:18px'>Includes</h3>
<table cellspacing='0' cellpadding='0'>{"".join(parts)}</table>
<p style='color:#888; margin-top:14px'>What changed in each version: the “What's new” tab.</p>
"""


class HelpDialog(QDialog):
    def __init__(self, parent=None, tab: int = 0):
        super().__init__(parent)
        el = lang.code == "el"
        self.setWindowTitle("Βοήθεια — Synchron" if el else "Help — Synchron")
        self.resize(680, 640)
        tabs = QTabWidget()
        for title, html in ((("Οδηγός" if el else "Guide"), GUIDE_EL if el else GUIDE_EN),
                            (("Συντομεύσεις" if el else "Shortcuts"), keys_html()),
                            (("Σχετικά" if el else "About"), about_html()),
                            (("Τι νέο υπάρχει" if el else "What's new"), changelog_html())):
            b = QTextBrowser()
            b.setOpenExternalLinks(True)
            b.setHtml(html if title in ("Σχετικά", "About") else _platform(html))
            tabs.addTab(b, title)
        tabs.setCurrentIndex(tab)
        box = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        box.rejected.connect(self.reject)
        box.button(QDialogButtonBox.StandardButton.Close).setText("Κλείσιμο" if el else "Close")
        lay = QVBoxLayout(self)
        lay.addWidget(tabs)
        lay.addWidget(box)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
