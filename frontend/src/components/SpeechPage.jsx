import { View } from "../view.jsx";
import AudioRouting from "./AudioRouting.jsx";
import BoardMicrophone from "./BoardMicrophone.jsx";
import BrowserMicrophone from "./BrowserMicrophone.jsx";

export default function SpeechPage() {
  return (
    <View as="section" className={"page-panel"} id={"speechPage"}>
      <div className={"card wide-card"}>
        <div className={"card-head"}>
          <div>
            <div className={"eyebrow"}>
              {"Laptop communication · independent of TFT"}
            </div>
            <h2>{"BIDIRECTIONAL COMMUNICATION"}</h2>
            <p className={"sub"}>
              {
                "The two directions use separate browser audio and existing sign-recognition controls."
              }
            </p>
          </div>
        </div>
        <AudioRouting />
        <div className={"layout"}>
          <section className={"card wide-card"}>
            <div className={"card-head"}>
              <div>
                <h2>{"Speaking person → ISL user"}</h2>
                <p className={"sub"}>
                  {
                    "Choose the computer microphone or the ESP32-S3 microphone. Each source keeps its own editable transcript."
                  }
                </p>
              </div>
              <View as="div" className={"live-pill"} id={"speechState"}>
                <i className={"dot"}></i>
                <span>{"Microphone idle"}</span>
              </View>
            </div>
            <div className={"select-wrap"}>
              <label htmlFor={"speechSource"}>{"Speech input source"}</label>
              <View as="select" id={"speechSource"} initialValue={"browser"}>
                <option value={"browser"}>
                  {"Computer / browser microphone"}
                </option>
                <option value={"esp32"}>{"SIGNA DFR1154 microphone"}</option>
              </View>
              <View as="p" className={"hint"} id={"dfrMicAddress"}>
                {"Checking SIGNA microphone settings…"}
              </View>
            </div>
            <div className={"output"} aria-live={"polite"}>
              <div className={"label"}>{"Recognized speech / sentence"}</div>
              <View as="div" className={"out-text"} id={"speechOutput"}>
                {"No transcript yet."}
              </View>
              <div className={"out-foot"}>
                <View as="span" id={"speechOutputStatus"}>
                  {"Waiting for speech input."}
                </View>
                <View as="span" id={"speechOutputTiming"}></View>
              </div>
            </div>
            <BrowserMicrophone />
            <BoardMicrophone />
          </section>
          <section className={"card wide-card"}>
            <div className={"card-head"}>
              <div>
                <h2>{"ISL user → speaking person"}</h2>
                <p className={"sub"}>
                  {
                    "Continue using the existing camera, model and sentence composer on the Sign → Speech tab."
                  }
                </p>
              </div>
              <View as="div" className={"live-pill"} id={"signOutputState"}>
                <i className={"dot"}></i>
                <span>{"Waiting for confirmed message"}</span>
              </View>
            </div>
            <div className={"select-wrap"}>
              <label htmlFor={"ttsLanguage"}>{"Laptop speech language"}</label>
              <View as="select" id={"ttsLanguage"} initialValue={"en-IN"}>
                <option value={"en-IN"}>{"English (India)"}</option>
                <option value={"hi-IN"}>{"Hindi"}</option>
                <option value={"kn-IN"}>{"Kannada"}</option>
              </View>
              <View as="p" className={"hint"} id={"ttsSupport"}>
                {"Checking installed browser voices…"}
              </View>
            </div>
            <label className={"label"} htmlFor={"signMessage"}>
              {"Confirmed or editable English message"}
            </label>
            <View
              as="textarea"
              className={"speech-box"}
              id={"signMessage"}
              rows={"4"}
              placeholder={
                "Complete and confirm a sentence on the Sign → Speech tab."
              }
            ></View>
            <div className={"btn-row"}>
              <View
                as="button"
                className={"btn secondary"}
                id={"confirmSignMessage"}
              >
                {"Confirm message"}
              </View>
              <View
                as="button"
                className={"btn primary"}
                id={"speakSignMessage"}
              >
                {"Speak"}
              </View>
              <View as="button" className={"btn ghost"} id={"stopSpeaking"}>
                {"Stop speaking"}
              </View>
              <View as="button" className={"btn ghost"} id={"replaySpeaking"}>
                {"Replay"}
              </View>
            </div>
            <div className={"divider"}></div>
            <h3 className={"section-title"}>{"Speech → sign reference"}</h3>
            <View as="p" className={"sub"} id={"signMapStatus"}>
              {"No sign assets are bundled yet."}
            </View>
            <View
              as="div"
              className={"sent-labels"}
              id={"speechGlosses"}
            ></View>
            <View as="div" className={"asset-placeholder"} id={"assetDisplay"}>
              {
                "Supported text can map to gloss labels. Supply verified ISL sign clips to show a genuine visual representation."
              }
            </View>
            <View
              as="div"
              className={"history-list"}
              id={"unsupportedWords"}
            ></View>
          </section>
        </div>
      </div>
    </View>
  );
}
