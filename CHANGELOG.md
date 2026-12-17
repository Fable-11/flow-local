# Changelog

Every release has a version number (shown in the app under the logo and by `python -m flow --version`)
and a git tag, so you can go back to any of them. See "Going back to an earlier version" in the README.

## 0.15.0 (not released yet)

- Any language pair: Settings > Language now has a main language (any of the about 100 the speech
  model knows) and an optional second one, instead of fixed English and Arabic. Each part of a
  dictation is still written in the language it was spoken in, chosen between your two. With one
  language, the language check is skipped. English and Arabic stay the default, so nothing changes
  for existing setups.
- The language label of each dictation comes from its alphabet (Latin, Cyrillic, Hebrew, Devanagari
  and more), and Insights and the Home list name and colour your two languages.
- The AI cleanup is told your languages when they are not English and Arabic, so it does not
  translate between them.
- `flow transcribe --languages fr,de` picks the languages on the command line.

## 0.14.3 (not released yet)

- Safer pasting: only a real copied text proves an app is quick. A clipboard tool that touches the
  clipboard could otherwise shorten the check and let a paste replace text after the cursor.
- When the video card is full, the AI model now stays out for 10 minutes instead of loading again
  after each dictation, and the limit is 400 MB free (an ordinary desktop with both models loaded
  keeps about 900 MB). It only steps out before the speech model loads when room is short.
- The Flow Bar repair waits longer each time a rebuild does not help, so a background that fools
  the check cannot make it rebuild the bar every minute.

## 0.14.2 (not released yet)

- Faster: the speech model stays ready. Balanced memory used to unload it after 10 quiet minutes,
  so the first dictation after every break waited for it to load again (113 times in two weeks,
  3 seconds normally and up to a minute when the video card was busy). Only the large AI model is
  let go when idle. The lowest-memory setting still frees both.
- Faster when the video card is full (a game, for example): the speech model gets the card first.
  The AI model steps out before the speech model loads, and while you speak if less than 700 MB of
  video memory is free; that dictation is tidied by the rules. Before, both crawled in shared
  memory and a 15-second dictation could take 25 seconds.
- Faster pasting: when an app has just copied quickly, the check for text after the cursor takes
  0.15 s instead of 0.5 s.
- Fixed: the Flow Bar could stay "shown" with no picture on the screen. The bar now checks the
  screen itself; a missing picture is repainted, then shown again, then the bar is rebuilt.
- The log records the whole wait after you let go, including getting the speech model ready.

## 0.14.1 (not released yet)

- The translate shortcut has its own drawing on Home: Ctrl, Win and Shift held down, the Flow Bar
  showing a two-arrow translate mark, then the translated line. It used to borrow push-to-talk's.

## 0.14.0 (not released yet)

- New: "Fix a word" under the dictations on Home. Select a dictation, click it and type only the
  word it should have written ("impeccable"). Flow Local finds the word it misheard, shows you the
  pair, and after your yes fixes that dictation and writes the right word next time you say it.

## 0.13.1 (not released yet)

- Fixed: the AI cleanup could drop a "not", "never" or "don't" (or Arabic "ما", "لا", "ليس") and
  say the opposite of what you meant ("I do not want you to change it" became "I do want you to
  change it"). Such a cleanup is now rejected and your own words are kept. Spoken self-corrections
  ("Office 2019, no, Office 2021", "slide 15, not 15") and stutters ("not not") are still tidied.

## 0.13.0 (not released yet)

- New: translate while you dictate. Hold Ctrl+Win+Shift, speak in Arabic or English, let go: the
  text is pasted in English, or in Arabic if you choose that in Settings > Shortcuts. It runs on the
  local AI model, so nothing leaves your PC. A dictated request ("write me a function") is
  translated, never carried out. If the AI is not running, your own words are pasted and the Flow
  Bar says so. The shortcut can be changed like the others, and Home shows how it works.

## 0.12.4 (not released yet)

- Fixed: on a short or unclear recording the speech model could write back part of your dictionary
  list ("Python, PDF, PDF, PDF,") instead of what you said. When the text has the shape of that
  list, the recording is read again without the list, so your real words still come through.

## 0.12.3 (not released yet)

- Fixed: the Flow Bar could vanish from a monitor while the app kept working. Sleep, wake, a monitor
  switching off, a resolution change or another always-on-top window could hide it, move it or
  push it under other windows, and an idle bar never checked again. Every two seconds each bar now
  makes sure it is shown, in place, on top and drawn; a dictation in progress is not touched.

## 0.12.2 (not released yet)

- Fixed: the desktop and Start-menu shortcuts kept the old blue icon after the new look. The icon
  file was only drawn when the shortcuts were made, under a name that never changed, so Windows
  kept showing its cached picture. The file name now follows the drawing, and at start the app
  points the shortcuts you already have at the current icon (it never creates ones you deleted).

## 0.12.1 (not released yet)

- Fixed: "the one I want" could become "the one eye want", and "top left is" "top left eyes". The
  eye fix now only acts after my, your, their and our ("my I hurts").
- Fixed: a word the dictionary learned with a capital ("Code", "Link") was capitalised in every
  sentence. When the speech model itself writes the word in lowercase at least as often, it is an
  everyday word and is left alone; names keep their capital.
- A pause the speech model writes as "..." is kept. It used to become a full stop and start a
  sentence nobody said ("the. The garden").
- The AI cleanup is rejected when it swaps who is speaking or spoken to ("the files I have" became
  "the files you have"). Your own words are kept instead.

## 0.12.0 (not released yet)

- Insights: point at a day in the week chart, or move with the arrow keys, and a small card shows
  that day's words, the English and Arabic split and how far it was from your average. The whole
  column answers the pointer, not only the bar.
- Fixed: a tall bar could cover the "Your average" label. The average now sits in the legend, next
  to a dashed sample of its line.
- Home, Shortcuts: rest the pointer on a shortcut for a moment and its story plays; passing over
  the list does nothing.

## 0.11.0 (not released yet)

- Home, Shortcuts: click a shortcut and a drawing of a keyboard and screen plays how it works,
  step by step, with your own keys in the caption. Push-to-talk, hands-free, Command Mode and Fix
  last word each have their own story. Click the drawing to play it again, or use the arrow keys
  to step through it. It plays once and never loops.

## 0.10.0 (not released yet)

- Speaking from across the desk works much better. The start sound used to be muted with a fixed
  loudness limit that a distant voice never reaches, so the first word said while it played was
  erased. The mute now compares with the room's own noise. On test recordings made to sound like a
  voice 1 m away, wrong words fell from 8.6% to 3.8%, the same as speaking up close.
- Background noise alone no longer turns into "Thank you." or "You": when a recording is barely
  above the room's noise, a short result the speech model is unsure of is dropped.
- Settings, Microphone: an interactive drawing for speaking from a distance. Click it, use the
  arrow keys or pick a chip to see the headset mic lying on the desk, turned toward you, or the
  laptop's own microphones, each with a line on what it means for what the app hears.
- Lists: "the first page ... the second page", "my second try" and talking about the words "first
  and second" no longer become numbered lists. A spoken list needs three items (first, second,
  third). The AI cleanup is rejected when it makes a list you did not dictate; your own sentences
  are kept instead.

## 0.9.2 (not released yet)

- Privacy: the log file no longer holds what you said. It used to record the text of every
  dictation, even with history turned off; now it keeps sizes and timings only, and log files from
  older versions are deleted once on the first start. Your words live in History alone, which you
  can switch off.
- The AI cleanup is rejected when it moves your clauses around (a fluent rewrite that can change the
  meaning while using only words you said). Your own word order is kept instead.
- A hesitation that trails off ("..., uh...") is removed like other fillers, and a capitalised "Um"
  before a name is left alone.
- `python -m flow doctor` says when the log was last written and whether it holds errors.

## 0.9.1 (not released yet)

- Fixed: scrolling a page with the mouse wheel could change a setting when the pointer passed over a
  dropdown, number box or slider. The wheel now always scrolls the page; settings change only by
  clicking, typing or the keyboard.

## 0.9.0 (not released yet)

- Flow Bar: one state now hands over to the next (the trace fades into the spinner, the check mark
  draws itself), and after a dictation it shows how many words went in, for example "42 words".
- Home: each recent dictation has a small mark in its language colour (ember English, sage Arabic,
  the same colours as the Insights chart) and the app is shown as a quiet badge.
- Settings: a search box narrows the page to matching settings, and a row of section chips jumps
  straight to Shortcuts, Microphone, Cleanup and the rest.

## 0.8.1 (not released yet)

- Insights tells a story now. The typing time you saved is the lead number. The week chart splits
  each day into English (ember) and Arabic (sage), shows today at full strength, and draws a dashed
  line at your usual day, with a sentence saying how today compares. A new list shows which apps you
  dictate into most.
- Dictionary and Snippets: tables fit their rows instead of sitting in a tall empty box, and the
  Uses column shows a small bar so your most-used words stand out.

## 0.8.0 (not released yet)

- New look. Graphite greys with one ember accent replace the blue. The voice trace (rounded bars that
  follow how loudly you speak) is the app's mark: live and ember in the Flow Bar, and on Home as a
  still trace of your last dictation.
- Home opens with what matters now: the status, today's words, dictations and typing time saved, and
  your last dictation. Shortcuts sit in two compact columns.
- Insights shows its numbers as large figures above a bigger week chart, with today in ember.
- Style shows each tone as a card with its example sentence; click a card to choose it.
- Flow Bar: each mode has its own mark (a dot for hold-to-talk, a ring for hands-free, a chevron for
  Command Mode), the trace follows your voice smoothly, and nothing pulses any more. The tray icon
  matches.

## 0.7.5 (not released yet)

- Polished: spacing, padding and corner radii now follow one 4 px grid and one radius scale across
  the Hub. The Flow Bar and the tray icon take their colours from the app theme (the purple command
  colour is gone). The empty strip under the status on Home no longer shows when the AI cleanup has
  nothing to report. One settings hint was reworded.

## 0.7.4 (not released yet)

- Fixed: the end of the previous dictation could be eaten by the next one ("software." became
  "softwar"). While reading the text around the cursor, one lost key press could leave a character
  selected, and the paste replaced it. The app now checks that nothing is selected afterwards and
  collapses the selection if there is.

## 0.7.3 (not released yet)

- Fixed: every "and" came out as "And" in the middle of sentences. The self-learning dictionary had
  learned "And" as a name and then applied it everywhere. Everyday words (and, the, but, so...) are
  no longer learned, and an already learned entry for one of them is ignored.

## 0.7.2 (not released yet)

- Fixed: the AI cleanup sometimes put words in your mouth: it finished a sentence you had cut off
  ("I don't" became "I don't have the key") or added new words while rewording. The safety check
  now rejects those answers and the plain rule-based text is used instead.

## 0.7.1 (not released yet)

- Fixed: two dictations in the same text ran together ("friendHello"). Two causes. When the app
  could not read what was before the cursor, it forgot that the first dictation had just put text
  there and added no space. And a dictation in Arabic next to English text (or the other way round)
  skipped the space altogether. A space is now added in both cases. The memory of the last dictation
  in a window also lasts 5 minutes instead of 2.

## 0.7.0

- **The AI cleanup says what state it is in.** Home shows one line: ready, resting, switched off in
  Settings, Ollama not running, or the model not installed, each with what to do. Before, an Ollama
  that was not running meant plain-rules cleanup with no sign of it. If Ollama is installed but not
  running there is a **Start Ollama** button. Nothing starts Ollama by itself: it uses graphics
  memory, so it only starts when you press the button.
- **Recovery tools in the tray menu.** *Copy last dictation* (for when it was pasted somewhere
  unexpected or not at all) and *Restore other sounds now*. A new command
  `python -m flow restore-sounds` does the second one from outside the app, and the Stop Flow Local
  shortcut runs it, so force-stopping the app during a recording cannot leave programs muted.
- **`python -m flow selftest`**: a silent check that the microphone, data folder, clipboard,
  cleanup rules, volume mixer, Ollama and the speech model all work. The test voice goes to a file
  (nothing is played aloud), your clipboard is put back, and the report contains no user name,
  device names or dictations, so it is safe to paste into a bug report. `--hardware` adds the
  speech model and device.

## 0.6.0

- **Other sounds go quiet while you dictate.** Music, videos and calls keep playing but are muted
  (or lowered) while you speak, so they are not mixed into what you say, and they come back the
  moment you stop. Settings > Microphone > Other sounds: mute, lower, or leave them alone. It works
  per program through the Windows volume mixer, never touches Flow Local's own sounds or anything
  you had already muted, and does not override a change you make in the mixer meanwhile. A small
  record on disk means that even after a crash the next start puts everything back. A quick tap, or
  the shortcut turning into hands-free mode, never makes anything flicker.
- **No more 8-second waits.** When the AI model was not in memory, the first cleanup waited for it
  to load, gave up after 8 seconds and used the plain rules anyway: a long wait for nothing. Now a
  model that is not loaded is skipped at once (0.04 s instead of 8 s, measured), the plain rules
  clean the text, and the model loads in the background for the next dictation. The AI model is also
  woken by asking Ollama whether it is really loaded, instead of guessing from a timer, and the
  wait for a loaded model is 5 seconds at most.
- **The text goes where you are when it is ready.** If you move to another window or screen while
  the dictation is processed (a search box, a chat), it is pasted there, with the paste method and
  spacing of that window. (0.4.0 copied it to the clipboard instead, which was in the way.)
- The log line of each dictation now shows where the time went (speech, cleanup, insert).

## 0.5.0

Preparation for a public release.

- Settings > Cleanup > Ollama port, for people whose own Ollama listens elsewhere. Only the port
  can change: the address stays on this computer.
- Defaults that fit other computers: a graphics card with under 3.5 GB gets the smaller speech
  model, one under 5 GB gets the lighter cleanup model. Only a card that was actually read counts,
  an unreadable one changes nothing.
- The lighter cleanup model (qwen2.5:3b) is marked as non-commercial wherever it is recommended.
- `python -m flow doctor` shortens your home folder to `~`, so the report can be pasted without
  your Windows user name.
- `scripts/setup.ps1` asks before downloading the speech model (with its size) and carries on if
  the download fails. `-NoModel` skips it.
- `scripts/stop_flow.ps1` only stops this project's own processes, and the interpreter they start.
- README: supported languages stated plainly, a with/without Ollama table, hardware table that
  matches the code, no claims that nothing checks. New SECURITY.md, CONTRIBUTING.md, issue and pull
  request templates, a manual CI workflow. Corrected licence notices.
- Test sentences are all invented, none are taken from real dictations.

## 0.4.0

- About 1.2 GB less video memory. On graphics cards with 8 GB or less (where the speech model and
  the AI model share the card) the speech model now runs in a smaller form: measured 1.1 GB instead
  of 2.3 GB, as fast or slightly faster, same text on the test clips. Bigger cards keep the most
  exact form. Settings > Memory > Speech model precision lets you choose either one yourself.
- Safer cursor reading: if an app is slow to answer, a selection could be left behind and the
  paste would replace your own text. The probe now looks twice and gives up if the window changes.
- If the keyboard focus moves to a different program while a dictation is processed, the text is
  copied (press Ctrl+V) instead of being pasted into an app you did not dictate into.
- If the microphone was unplugged or changed, recording reopens it once by itself.
- Clearer messages: "Clipboard busy", "Out of memory", "Took too long" instead of "Something went
  wrong".
- The language shown in the history now follows the text that was written, so English text is no
  longer labelled Arabic.
- The Hub window loads when it is first opened, which makes start-up lighter.

## 0.3.3

- Self-corrections are resolved by rules that work without the AI model: "send it to Ahmed, no no,
  I mean Omar" becomes "send it to Omar", "the red one, actually no, the blue one" keeps the blue
  one, "so I think we should, no no, what I want to say is..." drops the abandoned beginning, and
  "how to start, how to start, I mean" collapses. Names, days, Arabic words ("لا لا قصدي", "أقصد",
  "لا بل") and phrases that repeat the opening words are handled; numbers keep their own rules.
  Before this, a correction only worked for numbers or when the AI model answered in time, so long
  dictations often kept both versions.
- Careful by design: nothing is deleted when the phrase is part of the sentence ("I mean business",
  "no problem", "sorry for the delay"), when you are talking about the feature itself ("say no no I
  mean this"), inside quotes, or when the new part points back at earlier words ("send it to
  Omar"). Then both versions stay, or the AI model decides.
- "Scratch that" no longer deletes when it is only mentioned, and never erases a whole unpunctuated
  dictation (at most the last 12 words).
- The AI model is told to drop the abandoned words only when the speaker clearly takes them back,
  and to keep everything when unsure.

## 0.3.2

- Fixed English and Arabic in one dictation. The language is now taken from the audio, part by part
  (the recording is cut at pauses), instead of being fixed by the setting or by one guess for the
  whole recording. A language fixed in advance made the speech model invent text when the speech
  was in the other language: with the setting on Arabic, "use skill superpowers" came out as
  "subscribe to the channel" in Arabic, and the English at the end of a dictation turned into Arabic
  nonsense.
- The language setting is now "English and Arabic (automatic)", "English first" or "Arabic first":
  both languages are understood in every case and the choice only decides close calls.
- When the audio is unclear the app also tries the other language and keeps the more confident
  result. Stock invented phrases ("subscribe to the channel") are dropped instead of inserted.
- A recording that is all one language is still decoded in one pass, so its context is kept.

## 0.3.1

- Symbols said aloud are written as the symbol: "underscore" becomes _, "at sign" (also heard as
  "add sign" or "at the rate") becomes @, "hashtag", "dollar sign", "percent sign", "ampersand",
  "plus sign", "equals sign", brackets and "back slash" likewise. "dot" becomes a dot where that is
  clearly meant ("index dot js", "three dot five"), and "slash" in pairs like "yes slash no".
- "at gmail dot com" (also yahoo, outlook, hotmail, icloud and similar) becomes @gmail.com, so
  "john underscore smith at sign gmail dot com" gives john_smith@gmail.com.
- Results such as user_name, #flow, index.js or a/b are protected from the cleanup step, so they
  keep their exact spelling and are not capitalised.
- Ordinary sentences are left alone: "she put a dot on the map", "the at sign is on my keyboard".
  Controlled by Settings > Cleanup > Spoken commands.

## 0.3.0

- Dictionary words are now replaced automatically when the speech model writes something that
  sounds like them ("cuber nettys" becomes the word you added), without typing a spoken form.
  It is strict on purpose: only words you added yourself, one word must be a near-typo, and
  several words must have the same consonant sounds. Every replacement is listed on the Dictionary
  page under Automatic replacements, where "Stop this replacement" ends a wrong one for good.
- Learned words only change capitalisation. They no longer steer the speech model until they have
  been used twice, so a wrongly learned word cannot make correct speech come out wrong.
- Links and email addresses said aloud are written as typed: "github dot com slash flow" becomes
  github.com/flow, "sara at gmail dot com" becomes sara@gmail.com. They are no longer capitalised
  or given a full stop.
- Dictating in the middle of text: the first letter, the spaces and the final full stop now fit the
  text around the cursor (no stray capital or dot in the middle of a sentence). It reads the
  characters next to the cursor in browsers, Word, Outlook, Slack, Discord, Teams, WhatsApp and a
  few other apps, never when text is selected, and puts the cursor and clipboard back. Switch off
  in Settings > Cleanup > Fit to the text around the cursor.

## 0.2.0

- The dictionary can suggest words on the Flow Bar. A small prompt with Add and a close button
  lasts 10 seconds. It is rare on purpose: at most 3 a day, 10 minutes apart, and it backs off if
  ignored. A dismissed word is never offered again.
- Settings > Cleanup > Learn new words: add automatically, ask first, only list suggestions on the
  Dictionary page, or off.
- Look-alike words are fixed from context: "my I" becomes "my eye", "the Q" becomes "the queue",
  while "press the Q key", "Q and A" and "I think" are left alone.
- Settings > Display and sound > Show the Flow Bar on: new choice "Main screen only", and every
  connected monitor listed by its name (for example "Acme ...") to pin the bar to that one.
- Mixed English and Arabic: when pauses split a dictation into English and Arabic parts, each part
  is now written in its own script. Common phrases such as Assalamu alaikum and inshallah are
  written in Arabic even inside English text (Settings > Cleanup > Arabic phrases in Arabic script).
- Fixed: a short word said right as you press the shortcut lost its first syllable.
- Fixed: words said before pressing the shortcut could end up in the text.

## 0.1.1

- The dictionary learns recurring names and terms by itself.
- Names such as Claude, ChatGPT and GitHub are corrected from context.

## 0.1.0

- First release: offline dictation with hotkeys, Flow Bar, Hub, dictionary, snippets, Command Mode,
  history and insights.
