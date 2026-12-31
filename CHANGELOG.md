# Changelog

What changed in each version, for the people who use the app. Each section becomes the
notes of that version's GitHub release.

## 1.12.0

- Each section has a ⋮ menu in place of its × button. Delete the section from there, or hide
  its checked items: the header then says how many are hidden, and Show checked items brings
  them back. What you hide is kept on your device and isn't hidden for anyone else.

## 1.11.3

- Right after an update, the dictation window could show its old look, with a plain white
  box, for up to an hour. It now always comes with the app's current version.

## 1.11.2

- The dictation window shows the section as it will look in the list: its name in a header
  row, then a row for each item. Fix any row in place; Enter goes to the next one, and × or
  Backspace in an empty one takes it out. Pasted lines become a row each.
- Behind the scenes: the app downloads less each time it opens, as the dictation window loads
  only when it's first used.

## 1.11.1

- The microphone button that dictates a section is now with the other ways to start one,
  next to **Add section** and the QR code button, instead of next to **Add**.
- A new list shows those buttons too, so it can start with a section. **Duplicate list** and
  **Delete list** appear once the list has an item or a name.

## 1.11.0

- **Dictate a whole section:** tap 🎤 next to **Add**, then **Speak**, and say the section's
  name and its items, pausing after each. Each item gets a line of its own, starting with a
  capital; fix anything, then **Add section** adds them all at once.
- Your speech is recognized on your phone, by TinyASR, Telegram's own speech recognizer:
  nothing you say leaves it. The first time, it downloads a 35 MB speech model, which stays on
  the phone.
- It understands English, Russian and Ukrainian, one at a time: pick with **EN**, **RU** or
  **UA**. It starts with your Telegram's language and remembers your choice.
- Where dictation can't run, the box still takes typing or pasting.
- The privacy policy says how dictation handles your voice.
- Behind the scenes: changes can be tried in a preview before they're released.

## 1.10.0

- **How to use** opens a guide to the app: at the bottom of the ☰ menu, and in an empty list.
  It's in Russian for users whose Telegram is in Russian.
- The version at the bottom of the menu opens these notes.
- How to use, the privacy policy and the version now share one line in the menu.

## 1.9.0

- Once a section has a bill or an amount, the list shows what all its sections spent in all,
  under the last item: "Total spent: €…".

## 1.8.2

- Fixed: since 1.8.1 the **Duplicate list** button showed a piece of the app's code instead
  of its name.

## 1.8.1

- Adding an item the list already has (ticked off or not, whatever its case) asks first. Say
  no and the text stays in the field.

## 1.8.0

- Each section has a **+** button that adds an item at the top of that section.

## 1.7.5

- Behind the scenes: new versions are checked and deployed faster. Nothing changes in the app.

## 1.7.4

- Behind the scenes: every proposed change is tested before it's accepted. Nothing changes in
  the app.

## 1.7.3

- Behind the scenes: the app's libraries are pinned to exact, checked versions and updated a
  week after their release. Nothing changes in the app.

## 1.7.2

- Behind the scenes: the app's libraries and tools are checked for updates every week. Nothing
  changes in the app.

## 1.7.1

- Behind the scenes: tests that keep the app fast and cheap to run. Nothing changes in the app.

## 1.7.0

- The app speaks Russian to users whose Telegram is in Russian, and so do the messages it
  shares. Everyone else gets English.

## 1.6.4

- The app starts at once from a copy of My lists kept on the device, instead of waiting for
  Telegram's cloud.

## 1.6.3

- A list opened from a link loads straight away, without waiting for My lists.

## 1.6.2

- Behind the scenes: the server handles unusual error replies from Telegram more carefully.
  Nothing changes in the app.

## 1.6.1

- Fixed: on Android, **Share** could do nothing the second time, when Telegram never reported
  how the last share had ended.

## 1.6.0

- **Share** sends a message with the list's name, a summary (items, how many are done, what was
  spent) and an **Open list** button, instead of a bare link.

## 1.5.0

- **Add to home screen** in the ☰ menu puts a shortcut to the app on the phone's home screen,
  where Telegram supports it.

## 1.4.0

- Scan a bill into a new section with the QR code button next to **Add section**, and name the
  section in the dialog that opens.

## 1.3.0

- Add an amount to a section by hand with **+€**, without a receipt.
- A long section name is cut short so its buttons fit beside it.

## 1.2.0

- Scan the QR code of a fiscal receipt into a section. The section then shows what it spent;
  tap the total to see its bills.

## 1.1.1

- Fixed: a dragged row couldn't move past a shorter row at the end of the list.

## 1.1.0

- **Duplicate list** starts a copy of the list, with the same items and sections, all unticked.

## 1.0.0

The first version: a shared checklist in Telegram, one list per link.

- Add, tick off, delete and reorder items; everyone with the link sees changes within seconds,
  highlighted, with who made them, and each ticked item says who ticked it.
- Name and rename lists; a list needs a name before it's shared.
- Sections that move with their items, collapse, rename, and delete with their items.
- My lists in the ☰ menu, the same on all your devices.
- Delete a list for everyone. Lists unchanged for 12 months are deleted automatically.
- A privacy policy, and the app's version, in the menu.
