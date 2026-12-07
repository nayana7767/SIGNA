import { View } from "../view.jsx";

export default function BoardMicrophone() {
  return (
    <View as="div" id={"esp32MicControls"} hidden>
      <h3 className={"section-title"}>{"ESP32-S3 microphone recording"}</h3>
      <p className={"hint"}>
        {
          "Press Start Recording, speak near the board for three seconds, then play or download the WAV here."
        }
      </p>
      <div className={"btn-row"}>
        <View as="button" className={"btn primary"} id={"recordDfrMic"}>
          {"Start Recording"}
        </View>
        <View as="button" className={"btn ghost"} id={"clearDfrSpeech"}>
          {"Clear DFR1154 text"}
        </View>
      </div>
      <View
        as="p"
        className={"hint"}
        id={"dfrMicStatus"}
        role={"status"}
        aria-live={"polite"}
      >
        {"Ready to record"}
      </View>
      <View
        as="audio"
        id={"dfrMicPlayback"}
        controls
        preload={"none"}
        aria-label={"Play the latest ESP32 microphone recording"}
        hidden
      ></View>
      <div className={"btn-row"}>
        <View
          as="a"
          className={"btn secondary mic-download"}
          id={"dfrMicDownload"}
          href={"#"}
          download={"signa-dfr1154-recording.wav"}
          hidden
        >
          {"Download recording"}
        </View>
      </div>
      <div className={"select-wrap"}>
        <label htmlFor={"dfrSpeechText"}>
          {"Editable DFR1154 speech text"}
        </label>
        <View
          as="textarea"
          className={"speech-box"}
          id={"dfrSpeechText"}
          placeholder={
            "Speech recognised by the SIGNA microphone appears here. This stays separate from the computer microphone transcript."
          }
        ></View>
        <View
          as="p"
          className={"hint"}
          id={"dfrInterimTranscript"}
          aria-live={"polite"}
        >
          {"Record a short message to begin."}
        </View>
      </div>
      <div className={"btn-row"}>
        <View as="button" className={"btn secondary"} id={"mapDfrSpeechBtn"}>
          {"Show supported signs"}
        </View>
      </div>
    </View>
  );
}
