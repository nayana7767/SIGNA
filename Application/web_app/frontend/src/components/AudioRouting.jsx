import { View } from "../view.jsx";

export default function AudioRouting() {
  return (
    <section
      className={"speaker-panel"}
      aria-label={"DFR1154 I2S speaker test and audio routing"}
    >
      <div className={"speaker-title"}>
        <span className={"speaker-icon"} aria-hidden={"true"}>
          {"♫"}
        </span>
        <div>
          <h3>{"DFR1154 ONBOARD I²S AUDIO"}</h3>
          <p>
            {
              "Wi-Fi test through the onboard MAX98357A amplifier · no DFPlayer or UART audio adapter"
            }
          </p>
        </div>
      </div>
      <div className={"speaker-controls audio-routing-grid"}>
        <div>
          <label htmlFor={"audioModeA"}>{"Speech transcript → ISL user"}</label>
          <View as="select" id={"audioModeA"} initialValue={"laptop"}>
            <option value={"laptop"}>{"Laptop speakers"}</option>
            <option value={"dfr1154"}>{"DFR1154 onboard speaker"}</option>
            <option value={"both"}>{"Laptop + DFR1154"}</option>
            <option value={"text"}>{"Text only"}</option>
          </View>
        </div>
        <div>
          <label htmlFor={"audioModeB"}>
            {"Confirmed sign sentence → speaking person"}
          </label>
          <View as="select" id={"audioModeB"} initialValue={"dfr1154"}>
            <option value={"dfr1154"}>{"DFR1154 onboard speaker"}</option>
            <option value={"laptop"}>{"Laptop speakers"}</option>
            <option value={"both"}>{"Laptop + DFR1154"}</option>
            <option value={"text"}>{"Text only"}</option>
          </View>
        </div>
      </div>
      <div className={"select-wrap"} style={{ marginTop: "12px" }}>
        <label htmlFor={"dfrSpeakerTestUrl"}>
          {"Known test WAV URL · laptop Wi-Fi address"}
        </label>
        <div className={"hardware-row"}>
          <View
            as="input"
            id={"dfrSpeakerTestUrl"}
            type={"url"}
            readOnly
            placeholder={"Detecting this laptop's Wi-Fi address…"}
          />
          <View
            as="button"
            className={"btn ghost"}
            id={"copyDfrSpeakerTestUrl"}
            type={"button"}
          >
            {"Copy URL"}
          </View>
        </div>
        <View as="p" className={"hint"} id={"dfrSpeakerTestInfo"}>
          {
            "Start SIGNA on the laptop and connect the laptop and DFR1154 to the same Wi-Fi network."
          }
        </View>
      </div>
      <div className={"speaker-actions"}>
        <View
          as="a"
          className={"btn speaker-test"}
          id={"openDfrSpeakerTest"}
          href={"#"}
          target={"_blank"}
          rel={"noopener"}
        >
          {"Open DFR1154 speaker test"}
        </View>
        <View
          as="button"
          className={"btn ghost"}
          id={"refreshDfrSpeakerTestUrl"}
          type={"button"}
        >
          {"Refresh test URL"}
        </View>
        <View
          as="button"
          className={"btn ghost"}
          id={"audioSpeakTranscript"}
          type={"button"}
        >
          {"Speak recognized transcript"}
        </View>
      </div>
      <p className={"speaker-technical"}>
        {"First flash the separate "}
        <code>{"Camera_Firmware_SIGNA_SpeakerTest"}</code>
        {
          " sketch. It serves play, stop, volume and status on the DFR1154 at port 81. COM7 remains for firmware upload/debug only. This standalone test does not yet connect SIGNA's dynamic sentence TTS; that integration follows after you confirm sound from the physical MX1.25 speaker. Supported speaker ratings: 4 Ω / 1.5 W or 8 Ω / 1 W."
        }
      </p>
      <View
        as="p"
        className={"speaker-state"}
        id={"dfrSpeakerTestStatus"}
        role={"status"}
        aria-live={"polite"}
      >
        {
          "Not physically tested. Listen at the speaker before reporting a pass."
        }
      </View>
    </section>
  );
}
