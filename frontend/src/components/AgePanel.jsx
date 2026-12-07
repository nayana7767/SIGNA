import { View } from "../view.jsx";

export default function AgePanel() {
  return (
    <section className={"card flow-card"}>
      <div className={"card-head"}>
        <div>
          <h2>{"1 · Age calibration"}</h2>
          <p className={"sub"}>
            {
              "After age models are ready, SIGNA measures for the selected duration, locks the estimate, and stops age inference."
            }
          </p>
        </div>
      </div>
      <div className={"age-box"}>
        <div className={"select-wrap"}>
          <label htmlFor={"ageDuration"}>{"Age observation window"}</label>
          <div className={"hardware-row"}>
            <View as="select" id={"ageDuration"} initialValue={"10"}>
              <option value={"10"}>{"10 seconds"}</option>
              <option value={"15"}>{"15 seconds"}</option>
              <option value={"20"}>{"20 seconds"}</option>
            </View>
            <View
              as="button"
              className={"btn ghost"}
              id={"saveAgeDuration"}
              type={"button"}
            >
              {"Save duration"}
            </View>
          </div>
          <View
            as="p"
            className={"hint"}
            id={"ageDurationStatus"}
            aria-live={"polite"}
          >
            {"10 seconds · applies to the next calibration."}
          </View>
        </div>
        <div className={"age-row"}>
          <div>
            <div className={"label"}>{"Age estimate · approximate"}</div>
            <View as="div" className={"age-value"} id={"ageValue"}>
              {"Waiting"}
            </View>
            <View as="div" className={"age-desc"} id={"ageDesc"}>
              {"Connect camera to load face/person models."}
            </View>
          </div>
          <View as="div" className={"timer"} id={"timer"}>
            <View as="span" id={"timerText"}>
              {"—"}
            </View>
          </View>
        </div>
        <div className={"btn-row"}>
          <View as="button" className={"btn ghost"} id={"skipAgeBtn"} disabled>
            {"Continue with age unknown"}
          </View>
          <View
            as="button"
            className={"btn ghost"}
            id={"recalibrateAgeBtn"}
            disabled
          >
            {"Recalibrate age"}
          </View>
        </div>
        <div className={"select-wrap"}>
          <label htmlFor={"audience"}>{"Audience wording style"}</label>
          <View as="select" id={"audience"} initialValue={"age"}>
            <option value={"age"}>{"Adapt for selected age"}</option>
            <option value={"simple"}>{"Simple and direct"}</option>
            <option value={"standard"}>{"Everyday wording"}</option>
            <option value={"detailed"}>{"More context"}</option>
          </View>
          <label htmlFor={"audienceAge"}>
            {"Age category · manual correction"}
          </label>
          <View as="select" id={"audienceAge"} initialValue={"auto"}>
            <option value={"auto"}>
              {"Use calibrated category (neutral if uncertain)"}
            </option>
            <option value={"Child"}>{"Child · 0–12"}</option>
            <option value={"Teenager"}>{"Teenager · 13–19"}</option>
            <option value={"Adult"}>{"Adult · 20–59"}</option>
            <option value={"Senior"}>{"Senior · 60+"}</option>
            <option value={"Neutral"}>
              {"Neutral wording · no age adaptation"}
            </option>
          </View>
          <View as="p" className={"hint"} id={"ageWordingNote"}>
            {
              "Age is estimated, not certain. Select a category manually at any time. Adaptation uses reviewed phrases and preserves the supported sentence's intent."
            }
          </View>
        </div>
      </div>
    </section>
  );
}
