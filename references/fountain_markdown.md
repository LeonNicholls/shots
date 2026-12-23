### **Fountain Markdown Cheat Sheet**

This cheat sheet summarizes the syntax rules for the Fountain screenplay format, based on the provided documentation.

#### **Document Structure**

* **Title Page:** Must be the very first text in the file. Format is Key: Value. Common keys include Title, Credit, Author, Source, Draft date, and Contact.

* **Page Breaks:** Indicated by a line containing three or more equals signs (\===).

* **Sections:** Optional structural markers (invisible in output). Use \# for Act, \#\# for Sequence, \#\#\# for Scene.

* **Synopses:** Optional descriptions for sections/scenes. Prefix a single line with \=. 

#### **Scene & Action**

* **Scene Headings:**  
  * Start with standard prefixes like INT, EXT, EST, INT./EXT, I/E.

  * **Force a Heading:** Start any line with a single period . to force it as a Scene Heading (e.g., .SNIPER SCOPE POV). 

  * **Scene Numbers:** Append numbers wrapped in \# (e.g., INT. HOUSE \- DAY \#1A\#). 

* **Action:** Any paragraph that isn't a Scene Heading, Character, or Dialogue. 

  * **Force Action:** Start a line with \! to force it as Action (useful if the line is all uppercase).

* **Transitions:**  
  * Must be uppercase, end in TO:, and have empty lines before and after.

  * **Force Transition:** Start any line with \> (e.g., \>Burn to White.).

#### **Dialogue**

* **Character:** A line entirely in uppercase with an empty line before it.

  * **Force Character:** Precede the name with @ (e.g., @McCLANE allows mixed case).

* **Dialogue:** The text immediately following a Character or Parenthetical line.

* **Parenthetical:** Wrapped in parentheses () on a line between Character and Dialogue.

* **Dual Dialogue:** Add a caret ^ after the second character's name.

* **Lyrics:** Start each line with a tilde \~.

#### **Formatting & Notes**

* **Emphasis:**  
  * *Italics*: \*text\*

  * **Bold**: \*\*text\*\*

  * ***Bold Italics***: \*\*\*text\*\*\*

  * *Underline*: \_text\_

* **Centered Text:** Bracket text with \> and \< (e.g., \>THE END\<).

* **Notes:** Enclose text in double brackets \[\[Note\]\]. Can be inline or distinct paragraphs.

* **Boneyard (Hide Text):** Wrap text in /\* and \*/ to omit it from the formatted output.


**Example Scene**

Here is how a scene looks using Fountain syntax:
```fountain
Title: THE PROGRAMMER  
Author: Jane Doe  
Draft date: 2025-01-01

EXT. CITY PARK \- DAY

A grim, grey day. ALICE (30s) sits on a bench, typing furiously on a laptop.

ALICE  
(muttering)  
Why won't this compile?

She hits the enter key hard.

\>SMASH CUT TO:

INT. SERVER ROOM \- MOMENTS LATER

Use a period to force a heading if needed:

.INSIDE THE MAINFRAME

Sparks fly from a server rack.

BOB  
It's overheating\!

ALICE (V.O.)  
Abort the process\!

BOB ^  
I'm trying\!

\[\[Note: Check if this terminology is accurate\]\]

\>FADE OUT.  
```