import { View } from "../view.jsx";
import SentenceHistory from "./SentenceHistory.jsx";
import SpeakerPanel from "./SpeakerPanel.jsx";

export default function ReviewPanel() {
  return (
    <section className={"card record-card"}>
      <div className={"card-head"}>
        <div>
          <h2>{"3 · Review & share"}</h2>
          <p className={"sub"}>
            {"Confirm each label before it becomes part of the message."}
          </p>
        </div>
      </div>
      <View as="div" className={"sent-labels"} id={"sentLabels"}></View>
      <View as="div" className={"sentence empty"} id={"sentence"} aria-live={"polite"}>
        {"Wait for a live sign suggestion and confirm it to start a sentence."}
      </View>
      <label className={"label"} htmlFor={"finalEdit"}>
        {"Edit the English sentence before finishing"}
      </label>
      <View
        as="textarea"
        className={"speech-box"}
        id={"finalEdit"}
        rows={"3"}
        placeholder={
          "A supported sentence will appear here; you can correct it before finishing."
        }
        disabled
      ></View>
      <div className={"btn-row"}>
        <View as="button" className={"btn ghost"} id={"undoBtn"} disabled>
          {"Undo"}
        </View>
        <View as="button" className={"btn ghost"} id={"clearBtn"} disabled>
          {"Clear sentence"}
        </View>
        <View as="button" className={"btn secondary"} id={"finishBtn"} disabled>
          {"Finish sentence"}
        </View>
      </div>
      <div className={"divider"}></div>
      <div className={"output"}>
        <div className={"label"}>{"Message preview"}</div>
        <View as="div" className={"out-text"} id={"outputText"} aria-live={"polite"}>
          {"No supported sentence yet."}
        </View>
        <div className={"out-foot"}>
          <View as="span" id={"styleLabel"}>
            {"Everyday wording"}
          </View>
          <View as="span" id={"sentenceTiming"}>
            {"Composer timing pending"}
          </View>
          <div>
            <View as="button" className={"copy-btn"} id={"copyBtn"} disabled>
              {"Copy"}
            </View>{" "}
            <View as="button" className={"copy-btn"} id={"speakBtn"} disabled>
              {"Speak"}
            </View>
          </div>
        </div>
      </div>
      <div className={"hardware-row"}>
        <View
          as="input"
          id={"signaBase"}
          type={"url"}
          placeholder={"Display ESP32 base URL (optional)"}
        />
        <View as="button" className={"btn ghost"} id={"sendButton"} disabled>
          {"Send to display"}
        </View>
      </div>
      <View as="p" className={"hint"} id={"hardwareStatus"}>
        {
          "Transmission needs a configured display controller; success requires its HTTP acknowledgement."
        }
      </View>
      <SpeakerPanel />
      <div className={"divider"}></div>
      <div className={"label"}>{"Finished sentence history"}</div>
      <SentenceHistory />
    </section>
  );
}
