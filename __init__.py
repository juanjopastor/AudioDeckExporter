# Licensed under the MIT License. See LICENSE for the full terms.

import os
import re
import json
import random
import subprocess
import tempfile
from datetime import date
from aqt import mw
from aqt.qt import (
    QAction, QDialog, QVBoxLayout, QHBoxLayout, QLabel, 
    QComboBox, QDoubleSpinBox, QCheckBox, QPushButton, 
    QFileDialog, QMessageBox, QProgressDialog, Qt
)
from aqt.utils import showInfo, showWarning

ADDON_NAME = os.path.basename(os.path.dirname(os.path.abspath(__file__)))

def get_ffmpeg_paths():
    addon_dir = os.path.dirname(__file__)
    posibles_rutas = [
        addon_dir,
        os.path.join(addon_dir, "bin")
    ]
    ffmpeg_exe = "ffmpeg"
    ffprobe_exe = "ffprobe"
    
    for ruta in posibles_rutas:
        f_path = os.path.join(ruta, "ffmpeg.exe")
        p_path = os.path.join(ruta, "ffprobe.exe")
        if os.path.exists(f_path):
            ffmpeg_exe = f_path
        if os.path.exists(p_path):
            ffprobe_exe = p_path
            
    return ffmpeg_exe, ffprobe_exe

def get_audio_duration(ffprobe_path, file_path):
    cmd = [
        ffprobe_path,
        "-v", "quiet",
        "-print_format", "json",
        "-show_format",
        file_path
    ]
    startupinfo = subprocess.STARTUPINFO()
    startupinfo.dwFlags |= subprocess.STARTF_USESHOWWINDOW
    
    res = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, startupinfo=startupinfo)
    data = json.loads(res.stdout)
    return float(data["format"]["duration"])

def get_remaining_new_limit(deck_id):
    tree = mw.col.sched.deck_due_tree()
    
    def find_node(node):
        if node.deck_id == deck_id:
            return node
        for child in node.children:
            res = find_node(child)
            if res:
                return res
        return None

    node = find_node(tree)
    if node:
        return node.new_count
    return 0

def get_saved_export_settings(deck_id):
    config = mw.addonManager.getConfig(ADDON_NAME)
    if not isinstance(config, dict):
        return {}

    last_used = config.get("last_used", {})
    if not isinstance(last_used, dict):
        last_used = {}

    deck_settings = config.get("decks", {})
    if isinstance(deck_settings, dict):
        settings = deck_settings.get(str(deck_id))
        if isinstance(settings, dict):
            return dict(last_used, **settings)

    return last_used

def save_export_settings(deck_id, settings):
    config = mw.addonManager.getConfig(ADDON_NAME)
    if not isinstance(config, dict):
        config = {}

    deck_settings = config.get("decks", {})
    if not isinstance(deck_settings, dict):
        deck_settings = {}

    saved_settings = dict(settings)
    deck_settings[str(deck_id)] = saved_settings
    config["decks"] = deck_settings
    config["last_used"] = saved_settings
    mw.addonManager.writeConfig(ADDON_NAME, config)

class ExportAudioDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Audio Deck Exporter")
        self.setMinimumWidth(400)
        self.last_output_directory = os.path.join(os.path.expanduser("~"), "Desktop")
        self.setup_ui()

    def setup_ui(self):
        layout = QVBoxLayout(self)

        layout.addWidget(QLabel("<b>1. Select a deck:</b>"))
        self.deck_combo = QComboBox()
        decks = sorted([d.name for d in mw.col.decks.all_names_and_ids()])
        self.deck_combo.addItems(decks)
        
        # Select the deck currently active in Anki by default.
        current_deck = mw.col.decks.current()
        if current_deck and current_deck["name"] in decks:
            self.deck_combo.setCurrentText(current_deck["name"])
            
        layout.addWidget(self.deck_combo)

        layout.addWidget(QLabel("<b>2. Card order:</b>"))
        self.order_combo = QComboBox()
        self.order_combo.addItem("Random", "random")
        self.order_combo.addItem("New cards first", "new_first")
        self.order_combo.addItem("New cards last", "new_last")
        self.order_combo.addItem("New cards only", "new_only")
        self.order_combo.addItem("Review cards only", "review_only")
        layout.addWidget(self.order_combo)

        layout.addWidget(QLabel("<b>3. Audio grouping:</b>"))
        self.audio_grouping_combo = QComboBox()
        self.audio_grouping_combo.addItem(
            "Group all audio files for each card", "card"
        )
        self.audio_grouping_combo.addItem(
            "Group by card, with pauses between audio files", "card_with_pauses"
        )
        self.audio_grouping_combo.addItem(
            "Treat each audio file separately", "separate"
        )
        layout.addWidget(self.audio_grouping_combo)

        layout.addWidget(QLabel("<b>4. Pause after each audio file:</b>"))
        h_mult = QHBoxLayout()
        self.mult_spin = QDoubleSpinBox()
        self.mult_spin.setRange(0.0, 10.0)
        self.mult_spin.setSingleStep(0.1)
        self.mult_spin.setValue(1.5)
        self.mult_spin.setSuffix(" x audio duration")
        h_mult.addWidget(self.mult_spin)
        h_mult.addWidget(QLabel("+"))
        self.additional_silence_spin = QDoubleSpinBox()
        self.additional_silence_spin.setRange(0.0, 30.0)
        self.additional_silence_spin.setSingleStep(0.25)
        self.additional_silence_spin.setValue(0.0)
        self.additional_silence_spin.setSuffix(" fixed seconds")
        h_mult.addWidget(self.additional_silence_spin)
        layout.addLayout(h_mult)

        layout.addWidget(QLabel("<b>5. Repeat options:</b>"))
        self.repeat_check = QCheckBox("Repeat the audio after the pause")
        self.repeat_check.toggled.connect(self.toggle_repeat_options)
        layout.addWidget(self.repeat_check)

        h_repeat_pause = QHBoxLayout()
        self.repeat_multiplier_spin = QDoubleSpinBox()
        self.repeat_multiplier_spin.setRange(0.0, 10.0)
        self.repeat_multiplier_spin.setSingleStep(0.1)
        self.repeat_multiplier_spin.setValue(0.0)
        self.repeat_multiplier_spin.setSuffix(" x audio duration")
        self.repeat_multiplier_spin.setEnabled(False)
        h_repeat_pause.addWidget(self.repeat_multiplier_spin)
        h_repeat_pause.addWidget(QLabel("+"))
        self.fixed_spin = QDoubleSpinBox()
        self.fixed_spin.setRange(0.0, 30.0)
        self.fixed_spin.setSingleStep(0.25)
        self.fixed_spin.setValue(1.0)
        self.fixed_spin.setSuffix(" fixed seconds")
        self.fixed_spin.setEnabled(False)
        h_repeat_pause.addWidget(self.fixed_spin)
        layout.addLayout(h_repeat_pause)

        layout.addWidget(QLabel("<b>6. Pause between cards:</b>"))
        self.card_pause_spin = QDoubleSpinBox()
        self.card_pause_spin.setRange(0.0, 30.0)
        self.card_pause_spin.setSingleStep(0.25)
        self.card_pause_spin.setValue(0.0)
        self.card_pause_spin.setSuffix(" seconds")
        layout.addWidget(self.card_pause_spin)

        btn_layout = QHBoxLayout()
        self.export_btn = QPushButton("Export to MP3...")
        self.export_btn.clicked.connect(self.start_export)
        cancel_btn = QPushButton("Cancel")
        cancel_btn.clicked.connect(self.reject)
        btn_layout.addWidget(self.export_btn)
        btn_layout.addWidget(cancel_btn)
        layout.addLayout(btn_layout)

        self.deck_combo.currentIndexChanged.connect(
            self.load_settings_for_selected_deck
        )
        self.load_settings_for_selected_deck()

    def load_settings_for_selected_deck(self, *_):
        deck_name = self.deck_combo.currentText()
        if not deck_name:
            return

        self.last_output_directory = os.path.join(
            os.path.expanduser("~"), "Desktop"
        )
        deck_id = mw.col.decks.id_for_name(deck_name)
        settings = get_saved_export_settings(deck_id)

        order_index = self.order_combo.findData(settings.get("card_order"))
        if order_index >= 0:
            self.order_combo.setCurrentIndex(order_index)

        grouping_index = self.audio_grouping_combo.findData(
            settings.get("audio_grouping")
        )
        if grouping_index >= 0:
            self.audio_grouping_combo.setCurrentIndex(grouping_index)

        numeric_settings = (
            ("multiplier", self.mult_spin),
            ("additional_silence", self.additional_silence_spin),
            ("repeat_multiplier", self.repeat_multiplier_spin),
            ("fixed_silence", self.fixed_spin),
            ("card_silence", self.card_pause_spin),
        )
        for key, control in numeric_settings:
            value = settings.get(key)
            if isinstance(value, (int, float)) and not isinstance(value, bool):
                control.setValue(value)

        repeat_audio = settings.get("repeat_audio")
        if isinstance(repeat_audio, bool):
            self.repeat_check.setChecked(repeat_audio)

        output_directory = settings.get("output_directory")
        if isinstance(output_directory, str) and os.path.isdir(output_directory):
            self.last_output_directory = output_directory

    def toggle_repeat_options(self, checked):
        self.repeat_multiplier_spin.setEnabled(checked)
        self.fixed_spin.setEnabled(checked)

    def start_export(self):
        deck_name = self.deck_combo.currentText()
        deck_id = mw.col.decks.id_for_name(deck_name)
        multiplier = self.mult_spin.value()
        additional_silence = self.additional_silence_spin.value()
        repeat_audio = self.repeat_check.isChecked()
        repeat_multiplier = self.repeat_multiplier_spin.value()
        fixed_silence = self.fixed_spin.value()
        card_silence = self.card_pause_spin.value()
        audio_grouping = self.audio_grouping_combo.currentData()

        # 1. Get due review cards.
        due_ids = list(mw.col.find_cards(f'deck:"{deck_name}" is:due'))

        # 2. Get new cards, respecting the deck's order and daily limit.
        new_limit = get_remaining_new_limit(deck_id)
        all_new_ids = list(mw.col.find_cards(f'deck:"{deck_name}" is:new'))
        
        # The due value on new cards determines their display order.
        new_cards_sorted = sorted(
            [mw.col.get_card(cid) for cid in all_new_ids],
            key=lambda c: c.due
        )
        limited_new_ids = [c.id for c in new_cards_sorted[:new_limit]]

        card_order = self.order_combo.currentData()
        if card_order == "random":
            card_ids = due_ids + limited_new_ids
            random.shuffle(card_ids)
        elif card_order == "new_first":
            card_ids = limited_new_ids + due_ids
        elif card_order == "new_only":
            card_ids = limited_new_ids
        elif card_order == "review_only":
            card_ids = due_ids
        else:
            card_ids = due_ids + limited_new_ids

        if not card_ids:
            showWarning(
                "No cards are available for the current selection in this deck."
            )
            return

        media_dir = mw.col.media.dir()
        audio_groups = list()
        seen_notes = set()

        for cid in card_ids:
            card = mw.col.get_card(cid)
            note = card.note()
            
            if note.id in seen_notes:
                continue
            seen_notes.add(note.id)

            note_audio_files = list()
            for field_content in note.fields:
                for match in re.finditer(r'\[sound:(.*?)\]', field_content):
                    filename = match.group(1)
                    full_path = os.path.join(media_dir, filename)
                    if os.path.exists(full_path):
                        note_audio_files.append(full_path)
            
            if note_audio_files:
                audio_groups.append(note_audio_files)

        if not audio_groups:
            showWarning(
                "The selected cards do not contain any valid audio files."
            )
            return

        cards_with_audio = len(audio_groups)
        audio_count = sum(len(group) for group in audio_groups)
        card_end_indices = set()
        if audio_grouping == "separate":
            separate_audio_groups = []
            for audio_group in audio_groups:
                separate_audio_groups.extend([[audio_path] for audio_path in audio_group])
                card_end_indices.add(len(separate_audio_groups) - 1)
            audio_groups = separate_audio_groups
        else:
            card_end_indices = set(range(len(audio_groups)))

        grouping_labels = {
            "card": "all audio files for each card",
            "card_with_pauses": "audio files grouped by card with pauses",
            "separate": "each audio file separately",
        }
        confirmation = QMessageBox(self)
        confirmation.setWindowTitle("Confirm export")
        confirmation.setText(
            f"Deck to export: {deck_name}\n\n"
            f"- New card limit for today: {new_limit} "
            f"(available: {len(all_new_ids)})\n"
            f"- Due reviews: {len(due_ids)}\n"
            f"- Cards with audio: {cards_with_audio}\n"
            f"- Valid audio files: {audio_count}\n"
            f"- Pause between cards: {card_silence:g} seconds\n"
            f"- Grouping: {grouping_labels[audio_grouping]}"
        )
        continue_button = confirmation.addButton(
            "Continue", QMessageBox.ButtonRole.AcceptRole
        )
        confirmation.addButton("Cancel", QMessageBox.ButtonRole.RejectRole)
        confirmation.setDefaultButton(continue_button)
        confirmation.exec()
        if confirmation.clickedButton() != continue_button:
            return

        safe_deck_name = re.sub(r'[\\/*?:"<>|]', "_", deck_name)
        today_date = date.today().strftime("%Y%m%d")
        default_path = os.path.join(
            self.last_output_directory,
            f"{safe_deck_name}_review_{today_date}.mp3"
        )
        output_path, _ = QFileDialog.getSaveFileName(
            self, "Save MP3 file", default_path, "MP3 files (*.mp3)"
        )

        if not output_path:
            return

        output_directory = os.path.dirname(os.path.abspath(output_path))
        self.last_output_directory = output_directory
        save_export_settings(deck_id, {
            "card_order": self.order_combo.currentData(),
            "audio_grouping": self.audio_grouping_combo.currentData(),
            "multiplier": multiplier,
            "additional_silence": additional_silence,
            "repeat_audio": repeat_audio,
            "repeat_multiplier": repeat_multiplier,
            "fixed_silence": fixed_silence,
            "card_silence": card_silence,
            "output_directory": output_directory,
        })

        self.process_audio(
            audio_groups, output_path, multiplier, additional_silence,
            repeat_audio, repeat_multiplier, fixed_silence,
            cards_with_audio, audio_grouping, card_end_indices, card_silence
        )

    def process_audio(
        self, audio_groups, output_path, multiplier, additional_silence,
        repeat_audio, repeat_multiplier, fixed_silence, cards_with_audio,
        audio_grouping, card_end_indices, card_silence
    ):
        ffmpeg_exe, ffprobe_exe = get_ffmpeg_paths()
        audio_count = sum(len(audio_group) for audio_group in audio_groups)
        inter_audio_gap_count = sum(
            max(0, len(audio_group) - 1) for audio_group in audio_groups
        )
        has_card_boundary = any(
            card_end_idx < len(audio_groups) - 1
            for card_end_idx in card_end_indices
        )

        total_steps = audio_count + 1
        if (
            audio_grouping != "card_with_pauses"
            and (multiplier > 0 or additional_silence > 0)
        ):
            total_steps += len(audio_groups)
        if audio_grouping == "card_with_pauses":
            if multiplier > 0 or additional_silence > 0:
                total_steps += inter_audio_gap_count
            if repeat_audio and (repeat_multiplier > 0 or fixed_silence > 0):
                total_steps += inter_audio_gap_count
        if repeat_audio:
            if repeat_multiplier > 0:
                total_steps += len(audio_groups)
            if fixed_silence > 0:
                total_steps += 1
        if card_silence > 0 and has_card_boundary:
            total_steps += 1

        progress = QProgressDialog(
            "Processing audio and generating pauses...",
            "Cancel", 0, total_steps, self
        )
        progress.setWindowModality(Qt.WindowModality.WindowModal)
        progress.show()

        progress_state = [0]

        def advance_progress(label):
            progress_state[0] += 1
            progress.setLabelText(label)
            progress.setValue(progress_state[0])
            if progress.wasCanceled():
                progress.close()
                return False
            return True

        startupinfo = subprocess.STARTUPINFO()
        startupinfo.dwFlags |= subprocess.STARTF_USESHOWWINDOW

        try:
            with tempfile.TemporaryDirectory() as temp_dir:
                concat_list_path = os.path.join(temp_dir, "lista.txt")
                
                fixed_silence_path = None
                if repeat_audio and fixed_silence > 0:
                    fixed_silence_path = os.path.join(temp_dir, "fixed_silence.mp3")
                    subprocess.run([
                        ffmpeg_exe, "-y", "-f", "lavfi", "-i", "anullsrc=r=44100:cl=mono",
                        "-t", str(fixed_silence), "-q:a", "9", "-acodec", "libmp3lame", fixed_silence_path
                    ], stdout=subprocess.PIPE, stderr=subprocess.PIPE, startupinfo=startupinfo, check=True)
                    if not advance_progress("Preparing repeat pause..."):
                        return

                card_silence_path = None
                if card_silence > 0 and has_card_boundary:
                    card_silence_path = os.path.join(temp_dir, "card_silence.mp3")
                    subprocess.run([
                        ffmpeg_exe, "-y", "-f", "lavfi", "-i", "anullsrc=r=44100:cl=mono",
                        "-t", str(card_silence), "-q:a", "9", "-acodec", "libmp3lame",
                        card_silence_path
                    ], stdout=subprocess.PIPE, stderr=subprocess.PIPE, startupinfo=startupinfo, check=True)
                    if not advance_progress("Preparing pause between cards..."):
                        return

                with open(concat_list_path, "w", encoding="utf-8") as f_list:
                    for idx, audio_group in enumerate(audio_groups):
                        if progress.wasCanceled():
                            progress.close()
                            return

                        normalized_audio_files = list()
                        audio_durations = list()
                        duration = 0.0
                        for audio_idx, audio_path in enumerate(audio_group):
                            norm_audio = os.path.join(
                                temp_dir, f"norm_{idx}_{audio_idx}.mp3"
                            )
                            subprocess.run([
                                ffmpeg_exe, "-y", "-i", audio_path,
                                "-ar", "44100", "-ac", "1", "-b:a", "128k", norm_audio
                            ], stdout=subprocess.PIPE, stderr=subprocess.PIPE, startupinfo=startupinfo, check=True)
                            audio_duration = get_audio_duration(ffprobe_exe, norm_audio)
                            if not advance_progress("Normalizing audio..."):
                                return
                            duration += audio_duration
                            audio_durations.append(audio_duration)
                            normalized_audio_files.append(norm_audio)

                        inter_audio_silence_paths = dict()
                        if audio_grouping == "card_with_pauses":
                            for audio_idx, audio_duration in enumerate(audio_durations[:-1]):
                                inter_audio_duration = (
                                    audio_duration * multiplier + additional_silence
                                )
                                if inter_audio_duration > 0:
                                    inter_audio_silence = os.path.join(
                                        temp_dir, f"inter_sil_{idx}_{audio_idx}.mp3"
                                    )
                                    subprocess.run([
                                        ffmpeg_exe, "-y", "-f", "lavfi", "-i",
                                        "anullsrc=r=44100:cl=mono",
                                        "-t", f"{inter_audio_duration:.3f}",
                                        "-b:a", "128k", inter_audio_silence
                                    ], stdout=subprocess.PIPE, stderr=subprocess.PIPE, startupinfo=startupinfo, check=True)
                                    if not advance_progress(
                                        "Generating pauses between audio files..."
                                    ):
                                        return
                                    inter_audio_silence_paths[audio_idx] = inter_audio_silence

                        repeat_inter_audio_silence_paths = dict()
                        if audio_grouping == "card_with_pauses" and repeat_audio:
                            for audio_idx, audio_duration in enumerate(audio_durations[:-1]):
                                repeat_inter_audio_duration = (
                                    audio_duration * repeat_multiplier + fixed_silence
                                )
                                if repeat_inter_audio_duration > 0:
                                    repeat_inter_audio_silence = os.path.join(
                                        temp_dir, f"repeat_inter_sil_{idx}_{audio_idx}.mp3"
                                    )
                                    subprocess.run([
                                        ffmpeg_exe, "-y", "-f", "lavfi", "-i",
                                        "anullsrc=r=44100:cl=mono",
                                        "-t", f"{repeat_inter_audio_duration:.3f}",
                                        "-b:a", "128k", repeat_inter_audio_silence
                                    ], stdout=subprocess.PIPE, stderr=subprocess.PIPE, startupinfo=startupinfo, check=True)
                                    if not advance_progress(
                                        "Generating pauses between repeated audio files..."
                                    ):
                                        return
                                    repeat_inter_audio_silence_paths[audio_idx] = (
                                        repeat_inter_audio_silence
                                    )

                        silence_duration = duration * multiplier + additional_silence

                        def write_audio_sequence(inter_audio_silence_paths):
                            for audio_idx, norm_audio in enumerate(normalized_audio_files):
                                safe_norm = norm_audio.replace("\\", "/")
                                f_list.write(f"file '{safe_norm}'\n")
                                inter_audio_silence = inter_audio_silence_paths.get(audio_idx)
                                if inter_audio_silence:
                                    safe_inter_silence = inter_audio_silence.replace("\\", "/")
                                    f_list.write(f"file '{safe_inter_silence}'\n")

                        write_audio_sequence(inter_audio_silence_paths)

                        if (
                            audio_grouping != "card_with_pauses"
                            and silence_duration > 0
                        ):
                            prop_silence = os.path.join(temp_dir, f"sil_{idx}.mp3")
                            subprocess.run([
                                ffmpeg_exe, "-y", "-f", "lavfi", "-i", "anullsrc=r=44100:cl=mono",
                                "-t", f"{silence_duration:.3f}", "-b:a", "128k", prop_silence
                            ], stdout=subprocess.PIPE, stderr=subprocess.PIPE, startupinfo=startupinfo, check=True)
                            if not advance_progress("Generating pause after audio..."):
                                return
                            safe_sil = prop_silence.replace("\\", "/")
                            f_list.write(f"file '{safe_sil}'\n")

                        if repeat_audio:
                            repeat_silence_duration = duration * repeat_multiplier
                            repeat_silence = None
                            if repeat_silence_duration > 0:
                                repeat_silence = os.path.join(
                                    temp_dir, f"repeat_sil_{idx}.mp3"
                                )
                                subprocess.run([
                                    ffmpeg_exe, "-y", "-f", "lavfi", "-i",
                                    "anullsrc=r=44100:cl=mono",
                                    "-t", f"{repeat_silence_duration:.3f}",
                                    "-b:a", "128k", repeat_silence
                                ], stdout=subprocess.PIPE, stderr=subprocess.PIPE, startupinfo=startupinfo, check=True)
                                if not advance_progress("Generating repeat pause..."):
                                    return

                            if audio_grouping == "card_with_pauses":
                                if repeat_silence:
                                    safe_repeat_silence = repeat_silence.replace("\\", "/")
                                    f_list.write(f"file '{safe_repeat_silence}'\n")
                                if fixed_silence_path:
                                    safe_fixed = fixed_silence_path.replace("\\", "/")
                                    f_list.write(f"file '{safe_fixed}'\n")

                            write_audio_sequence(repeat_inter_audio_silence_paths)

                            if audio_grouping != "card_with_pauses":
                                if repeat_silence:
                                    safe_repeat_silence = repeat_silence.replace("\\", "/")
                                    f_list.write(f"file '{safe_repeat_silence}'\n")
                                if fixed_silence_path:
                                    safe_fixed = fixed_silence_path.replace("\\", "/")
                                    f_list.write(f"file '{safe_fixed}'\n")

                        if (
                            card_silence_path
                            and idx in card_end_indices
                            and idx < len(audio_groups) - 1
                        ):
                            safe_card_silence = card_silence_path.replace("\\", "/")
                            f_list.write(f"file '{safe_card_silence}'\n")

                progress.setLabelText("Merging final MP3...")

                subprocess.run([
                    ffmpeg_exe, "-y", "-f", "concat", "-safe", "0",
                    "-i", concat_list_path, "-c", "copy", output_path
                ], stdout=subprocess.PIPE, stderr=subprocess.PIPE, startupinfo=startupinfo, check=True)

                if not advance_progress("Export completed."):
                    return

            processed_description = (
                f"Processed {len(audio_groups)} audio files individually."
                if audio_grouping == "separate"
                else f"Processed {cards_with_audio} cards."
            )
            showInfo(
                "Export completed successfully!\n\n"
                f"{processed_description}\nSaved to: {output_path}"
            )
            self.accept()

        except Exception as e:
            progress.close()
            showWarning(
                "Error while processing with FFmpeg.\n"
                "Make sure ffmpeg.exe and ffprobe.exe are in the add-on folder.\n\n"
                f"Technical details:\n{str(e)}"
            )

def open_export_dialog():
    dialog = ExportAudioDialog(mw)
    dialog.exec()

action = QAction("Audio Deck Exporter", mw)
action.triggered.connect(open_export_dialog)
mw.form.menuTools.addAction(action)
