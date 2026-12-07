import { View } from "../view.jsx";

export default function BrowserMicrophone() {
  return (
    <View as="div" id={"browserMicControls"}>
      <div className={"select-wrap"}>
        <label htmlFor={"recognitionLanguage"}>{"Speech input language"}</label>
        <View as="select" id={"recognitionLanguage"} initialValue={"en-IN"}>
          <option value={"en-IN"}>{"English (India)"}</option>
          <option value={"hi-IN"}>{"Hindi"}</option>
          <option value={"kn-IN"}>{"Kannada"}</option>
        </View>
        <View as="p" className={"hint"} id={"recognitionSupport"}>
          {
            "Language availability depends on the current browser and its speech provider."
          }
        </View>
      </div>
      <div className={"btn-row"}>
        <View as="button" className={"btn primary"} id={"listenBtn"}>
          {"Start listening"}
        </View>
        <View
          as="button"
          className={"btn ghost"}
          id={"pauseListenBtn"}
          disabled
        >
          {"Pause"}
        </View>
        <View as="button" className={"btn ghost"} id={"stopListenBtn"} disabled>
          {"Stop"}
        </View>
        <View as="button" className={"btn ghost"} id={"clearSpeechBtn"}>
          {"Clear"}
        </View>
      </div>
      <div className={"select-wrap"}>
        <label htmlFor={"speechText"}>{"Editable recognized message"}</label>
        <View
          as="textarea"
          className={"speech-box"}
          id={"speechText"}
          placeholder={
            "Live transcript appears here. You can edit it before sharing."
          }
        ></View>
        <View
          as="p"
          className={"hint"}
          id={"interimTranscript"}
          aria-live={"polite"}
        >
          {"Interim words will appear here while you speak."}
        </View>
      </div>
      <div className={"btn-row"}>
        <View as="button" className={"btn secondary"} id={"mapSpeechBtn"}>
          {"Show supported signs"}
        </View>
      </div>
      <p className={"hint"}>
        {
          "Recognition is not translation. Hindi or Kannada speech is transcribed in that language; SIGNA does not translate it into English."
        }
      </p>
    </View>
  );
}
