# Audio Deck Exporter

Audio Deck Exporter is an Anki desktop add-on that exports audio from selected deck cards into a single MP3 file. It can include due review cards and new cards that fit within the deck's remaining daily new-card limit.

The add-on finds Anki audio references in note fields (for example, `[sound:example.mp3]`) and includes files that exist in Anki's media collection.

## Requirements

- Anki desktop.
- Windows. The current implementation uses Windows-specific process handling and looks for `ffmpeg.exe` and `ffprobe.exe`.
- FFmpeg and FFprobe. The FFmpeg build must support the `libmp3lame` MP3 encoder.

The FFmpeg executables and their required DLLs are not included in this repository. Install them separately.

## Installation

1. Close Anki.
2. Download this repository as a ZIP from GitHub and extract it.
3. Copy the add-on files so that `__init__.py` is directly inside an `AudioDeckExporter` folder in Anki's add-ons directory:

   ```text
   %APPDATA%\Anki2\addons21\AudioDeckExporter\__init__.py
   ```

   If your Anki profile uses a different add-ons directory, use that directory instead. Make sure the file is not nested an extra level, such as `addons21\AudioDeckExporter\AudioDeckExporter\__init__.py`.
4. Create an `AudioDeckExporter\bin` folder and copy `ffmpeg.exe`, `ffprobe.exe`, and any DLLs required by your FFmpeg build into it. Alternatively, place the executables and their required DLLs next to `__init__.py`.
5. Start Anki. The add-on will appear under **Tools → Audio Deck Exporter**.

## Usage

1. In Anki, open **Tools → Audio Deck Exporter**.
2. Select a deck. The active deck is selected by default.
3. Choose which cards to include:
   - **Random**
   - **New cards first**
   - **New cards last**
   - **New cards only**
   - **Review cards only**
4. Choose how audio is grouped:
   - **Group all audio files for each card** keeps a card's audio together.
   - **Group by card, with pauses between audio files** inserts the configured pause between audio files belonging to the same card.
   - **Treat each audio file separately** processes each audio file as its own item.
5. Set the pause options. A duration multiplier is combined with the fixed-seconds value. You can also enable repetition and configure its pause, and set a pause between cards.
6. Confirm the export, choose the output MP3 location, and wait for processing to finish.

The suggested filename includes the deck name and current date, for example `English_review_20261228.mp3`.

## Saved settings

After you choose an output file, the add-on saves the selected options and output directory for that deck. When you use the add-on with a deck for the first time, it starts with the most recently saved options. Those options then become that deck's own settings.

## Troubleshooting

- If FFmpeg cannot be started, check that `ffmpeg.exe`, `ffprobe.exe`, and any required DLLs are in `AudioDeckExporter\bin` or next to `__init__.py`.
- If MP3 encoding fails, use an FFmpeg build that includes the `libmp3lame` encoder.

## License

This add-on is licensed under the [MIT License](LICENSE).
