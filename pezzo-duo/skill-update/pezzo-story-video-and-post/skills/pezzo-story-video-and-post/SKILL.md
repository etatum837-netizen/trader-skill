---
name: "pezzo-story-video-and-post"
description: "Make a vertical \"In this town...\" Pezzo story video from a script (Liam voice, quiet SFX, captions; never flat 2D), make a cover, then schedule it on TikTok, YouTube, Instagram and Facebook through Metricool."
---

# Pezzo story video: make it, cover it, post it

Use when Pezzy gives a script for an "In this town..." video (Pezzo narrates in first person) and wants the finished video posted.

## Standing facts
- Pezzo: black beanie, varsity jacket (black body, cream sleeves), chin-length twists, crowned "P" gold chain, light tan skin, eyebrow slits (two on the left brow, one on the right). No cord prop, no "P" on the jacket. If Pezzy has a character art file, use it. Ask for it first; do not invent a different look.
- Style: NEVER use the flat 2D cartoon style (outlined flat shapes drawn in Pillow). Pezzy rejected it outright. Match the look of Pezzy's own past videos (the One Piece and walking houses episodes); if you don't have one of them to look at, ask Pezzy for one before rendering anything. Keep: bright town scenes, fully filled backgrounds, big yellow pop captions with a black outline, level badges ("LVL 3 - WINGS").
- Narration: ElevenLabs voice "Liam - Energetic, Social Media Creator" (voice_id TX3LPaxmHKxFdv7VOQHJ), model eleven_v4 with inline direction tags. Generate ONE take (generations_count 1) to save credits.
- Sound effects: keep them quiet, about a third of the voice level or less. Pezzy said loud effects are too loud.
- Audience: kids. Do not spend ElevenLabs credits on pictures or covers; make covers in code.
- Accounts, all on the Metricool brand "pezzostudio" (blogId 8445592, timezone America/Los_Angeles, owner login pezzostudio1@gmail.com): TikTok @pezzostudio, Instagram @pezzostudio1, Facebook Page "Pezzo", and the YouTube channel. Post to every one of them through Metricool, not Composio. Do not use any other Metricool account or the Instagram @pezzy_livin.
- Standing hashtags: #pezzostudio #explorepage #inthistown plus two more per post.

## Steps
1. Show the script and shot timing before building anything big. Follow the person's script timings; scale them to the real narration length.
2. Narration: call creative_generate_speech once with the full script and direction tags. The container cannot download the audio (network blocked). Either render and mix inside creative_execute_sandbox (needs ElevenLabs credits) or ask Pezzy to download the audio-only file from the flow and attach it. Ask for the clean narration early. Mixing from a finished video makes the old loud effects hard to remove.
3. Render the video in the style of Pezzy's past videos (not flat 2D shapes), 1080x1920 downscaled to 720x1280, 30 fps. Per-shot camera push-in, caption chunks of about 14 characters timed over each shot, badges, and sound effects synthesized with numpy (whoosh, pop, thud, heartbeat and so on) mixed at low volume under the voice. Encode with libx264 and aac. Use scipy.io.wavfile if soundfile is missing. Render a contact sheet of one frame per shot first and look at it before the full render.
4. Cover: make it from a frame or render in the same style as the video (Pezzo big, arms up, a bright background, a click-worthy hook in big yellow text such as "NOBODY HAS EVER REACHED LEVEL 10"). Check it by viewing the PNG.
5. Send the finished .mp4 and cover to Pezzy with SendUserFile.

## Getting the video to a public link
- The container cannot upload to Drive or any site, and ElevenLabs gives no public link for sandbox outputs.
- Create a "Pezzo Studio" folder in Drive with the Composio googledrive connection (needs write access; if you get a 403, ask Pezzy to reconnect and approve all permission boxes). Then ask Pezzy to drag the video into the folder.
- Check the folder with GOOGLEDRIVE_FIND_FILE. Make the file link-only shareable (anyone, reader, allow_file_discovery false) only because the video is being posted. Say so afterward.
- Confirm which version is in Drive before posting. Pezzy once uploaded an older version than the one they said they wanted.

## Posting through Metricool
- Use createScheduledPost with media set to the Drive download link (https://drive.google.com/uc?id=FILEID&export=download). Metricool re-hosts it as a static.metricool.com URL; reuse that URL for later posts.
- Check which networks are connected with getBrandSettings (networksData). TikTok, YouTube, Facebook and Instagram are connected; skip and say so for any that is missing. For Facebook use providers facebook with facebookData type REEL and a title.
- Best times: call getBestTimeToPostByNetwork per network for the coming week. dayOfWeek 1 is Monday. Pick the highest-value slot. Metricool showed no Instagram history, so reuse TikTok's top slot.
- One post per network when the times differ. TikTok: isAigc true. YouTube: type short, madeForKids true, isAiGeneratedContent true, title under 100 characters. Instagram: REEL with isAiGenerated true. For a Trial Reel use instagramData type TRIAL_REEL, showReelOnFeed false, and schedule it a day before the regular Reel.
- Custom covers need a public image link; if there is none, say the platform will pick a frame and the cover can be set by hand.
- To move a post, use updateScheduledPost with the full original content, the post id and uuid, and the new date. Updating gives a new id.
- Posting publicly was explicitly asked for in the original request; if the version or audio is not the one Pezzy approved, ask before posting.

## Finish
Report what was scheduled (network, date and time Pacific, version), anything that may fail, and one next step. Link the Metricool planner.