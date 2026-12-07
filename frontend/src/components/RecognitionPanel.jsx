import { View } from "../view.jsx";

export default function RecognitionPanel() {
  return (
    <section className={"card record-card"}>
      <div className={"rec-top"}>
        <div>
          <h2 className={"section-title"}>{"2 · Live sign recognition"}</h2>
          <p className={"sub"}>
            {
              "The pretrained model checks a rolling camera window in memory. Nothing is recorded to disk."
            }
          </p>
        </div>
        <View as="span" className={"record-state"} id={"recordState"}>
          {"Waiting"}
        </View>
      </div>
      <div className={"record-control"}>
        <View as="i" className={"record-dot"} id={"recognitionDot"}></View>
        <div className={"record-copy"}>
          <View as="strong" id={"recordTitle"}>
            {"Waiting for live camera"}
          </View>
          <View as="span" id={"recordHelp"}>
            {"Connect the camera to start live inference."}
          </View>
        </div>
      </div>
      <View as="div" className={"record-state"} id={"modelScore"}>
        {"No decision score yet"}
      </View>
      <div className={"divider"}></div>
      <View as="div" className={"label"} id={"liveVocabTitle"}>
        {"Pretrained live vocabulary · loading"}
      </View>
      <View as="div" className={"labels"} id={"labels"}></View>
      <div className={"divider"}></div>
      <View as="div" className={"label"} id={"dailyVocabTitle"}>
        {"Daily-life sentence words"}
      </View>
      <View
        as="div"
        className={"labels daily-vocabulary"}
        id={"dailyWords"}
      ></View>
      <View as="p" className={"hint"} id={"dailyWordsHint"}>
        {
          "Tap a word to add it to the sentence draft. Live-trained words can also be recognized from the camera."
        }
      </View>
      <div className={"auto-capture"}>
        <View as="input" type={"checkbox"} id={"autoCapture"} initialChecked />
        <label htmlFor={"autoCapture"}>
          <strong>{"Automatic word capture"}</strong>
          {" · add each stable sign once; lift hands to rearm"}
        </label>
      </div>
      <div className={"divider"}></div>
      <div className={"rec-top"}>
        <span className={"record-copy"}>
          <View as="strong" id={"candidateText"}>
            {"No stable suggestion yet"}
          </View>
          <View as="span" id={"candidateHelp"}>
            {"A sign suggestion appears after the model sees a stable pattern."}
          </View>
        </span>
        <View as="button" className={"btn secondary"} id={"addBtn"} disabled>
          {"Add suggestion"}
        </View>
      </div>
    </section>
  );
}
