import { View } from "../view.jsx";

export default function SpeakerPanel() {
  return (
    <section
      className={"speaker-panel"}
      aria-label={"DFR1154 speaker controls"}
    >
      <div className={"speaker-title"}>
        <span className={"speaker-icon"} aria-hidden={"true"}>
          {"♫"}
        </span>
        <div>
          <h3>{"DFR1154 SPEAKER"}</h3>
          <p>{"Connect, tune speech, and play a test phrase"}</p>
        </div>
      </div>
      <div className={"speaker-option"} style={{ marginTop: "11px" }}>
        <label htmlFor={"speakerAddressMode"}>{"Address source"}</label>
        <View as="select" id={"speakerAddressMode"} initialValue={"camera"}>
          <option value={"camera"}>{"Match current Wi-Fi camera IP"}</option>
          <option value={"manual"}>{"Use a custom DFR1154 IP"}</option>
        </View>
      </div>
      <div className={"speaker-controls"}>
        <div>
          <label htmlFor={"speakerBase"}>{"Device IP address"}</label>
          <View
            as="input"
            id={"speakerBase"}
            type={"url"}
            spellCheck={"false"}
            placeholder={"http://192.168.0.106"}
          />
        </div>
        <div>
          <label htmlFor={"speakerPort"}>{"Port"}</label>
          <View
            as="input"
            id={"speakerPort"}
            type={"number"}
            min={"1"}
            max={"65535"}
            initialValue={"81"}
            inputMode={"numeric"}
          />
        </div>
      </div>
      <p className={"speaker-technical"}>
        {
          "Port 81 matches the SIGNA DFR1154 firmware bridge. A custom port must match its firmware listener. Camera video stays on port 80. The TR-WS-2014B is rated 7.2 Ω / 1 W, matching the board’s recommended 8 Ω / 1 W speaker class; connect it to the board’s speaker connector."
        }
      </p>
      <div className={"speaker-actions"}>
        <View
          as="button"
          className={"btn ghost"}
          id={"speakerCheck"}
          type={"button"}
        >
          {"Open speaker controls"}
        </View>
        <View
          as="button"
          className={"btn speaker-test"}
          id={"speakerTest"}
          type={"button"}
        >
          {"Open standalone I²S test"}
        </View>
        <View
          as="button"
          className={"btn secondary speaker-replay"}
          id={"speakerReplay"}
          type={"button"}
          disabled
        >
          {"Replay finished sentence"}
        </View>
      </div>
      <div className={"speaker-options"}>
        <div className={"speaker-option"}>
          <label htmlFor={"speakerVoice"}>{"Windows voice"}</label>
          <View as="select" id={"speakerVoice"} initialValue={""}>
            <option value={""}>{"Loading installed voices…"}</option>
          </View>
        </div>
        <div className={"speaker-option"}>
          <label htmlFor={"speakerRate"}>{"Speaking pace"}</label>
          <View as="select" id={"speakerRate"} initialValue={"0"}>
            <option value={"-2"}>{"Slow"}</option>
            <option value={"0"}>{"Normal"}</option>
            <option value={"2"}>{"Fast"}</option>
          </View>
        </div>
        <div className={"speaker-option wide"}>
          <label htmlFor={"speakerVolume"}>
            {"Output level "}
            <View
              as="span"
              className={"speaker-value"}
              id={"speakerVolumeValue"}
            >
              {"100%"}
            </View>
          </label>
          <View
            as="input"
            id={"speakerVolume"}
            type={"range"}
            min={"20"}
            max={"100"}
            step={"5"}
            initialValue={"100"}
          />
        </div>
        <label className={"speaker-auto wide"}>
          <View
            as="input"
            id={"autoSpeaker"}
            type={"checkbox"}
            initialChecked
          />
          <span>
            {
              "Automatically play a finished sentence using the selected sign-to-speech output"
            }
          </span>
        </label>
      </div>
      <View
        as="p"
        className={"speaker-state"}
        id={"speakerStatus"}
        role={"status"}
        aria-live={"polite"}
      >
        {
          "Set the current DFR1154 address. A connection check confirms the network listener; the test phrase confirms the playback path."
        }
      </View>
    </section>
  );
}
