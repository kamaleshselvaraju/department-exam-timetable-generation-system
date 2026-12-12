let currentShiftValue = "";
let academicYearValue = "";
let semesterTypeValue = "";
let generatedTimetableValue = [];


/* =========================================================
   PAGE INITIALIZATION
========================================================= */

document.addEventListener("DOMContentLoaded", async function () {

    setupButtons();

    const generateButton = document.getElementById("generateBtn");

    if (generateButton) {
        generateButton.disabled = true;
    }

    try {

        await Promise.all([
            loadCurrentShift(),
            loadAcademicSettings()
        ]);

        if (generateButton) {
            generateButton.disabled = false;
        }

    }
    catch (error) {

        console.error("Smart Timetable initialization error:", error);

        if (generateButton) {
            generateButton.disabled = true;
        }

        showStatus(
            "Unable to load the current shift or academic settings.",
            "error"
        );

    }

});


/* =========================================================
   BUTTON SETUP
========================================================= */

function setupButtons() {

    const generateButton =
        document.getElementById("generateBtn");

    const clearButton =
        document.getElementById("clearBtn");

    const replaceButton =
        document.getElementById("replaceBtn");

    if (generateButton) {
        generateButton.addEventListener(
            "click",
            generateSmartTimetable
        );
    }

    if (clearButton) {
        clearButton.addEventListener(
            "click",
            clearTimetable
        );
    }

    if (replaceButton) {
        replaceButton.addEventListener(
            "click",
            replaceManualTimetable
        );
    }

}


/* =========================================================
   CURRENT SHIFT
========================================================= */

async function loadCurrentShift() {

    const response =
        await fetch("/get_admin_shift");

    const data =
        await response.json();

    if (!response.ok || !data.success || !data.shift) {
        window.location.href = "/select_shift";
        throw new Error("Valid admin shift is required.");
    }

    currentShiftValue =
        String(data.shift).trim();

    const shiftElement =
        document.getElementById("currentShift");

    if (shiftElement) {
        shiftElement.textContent = currentShiftValue;
    }

    const eligibleClasses =
        currentShiftValue === "Shift II"
            ? ["BCA1", "BCA2"]
            : ["BCA1", "BCA2", "BCA3", "MCA1", "MCA2"];

    renderEligibleClasses(eligibleClasses);
}


/* =========================================================
   ACADEMIC SETTINGS
========================================================= */

async function loadAcademicSettings() {

    const response =
        await fetch("/get_active_settings");

    const data =
        await response.json();

    if (!response.ok) {
        throw new Error("Unable to load academic settings.");
    }

    academicYearValue =
        data.academic_year || "";

    semesterTypeValue =
        data.semester_type || "";

    const academicYear =
        document.getElementById("academicYear");

    const semesterType =
        document.getElementById("semesterType");

    if (academicYear) {
        academicYear.textContent =
            academicYearValue || "-";
    }

    if (semesterType) {
        semesterType.textContent =
            semesterTypeValue || "-";
    }
}


/* =========================================================
   ELIGIBLE CLASSES
========================================================= */

function renderEligibleClasses(classes) {

    const classScope =
        document.getElementById("classScope");

    if (!classScope) {
        return;
    }

    const displayNames = {
        BCA1: "I BCA",
        BCA2: "II BCA",
        BCA3: "III BCA",
        MCA1: "I MCA",
        MCA2: "II MCA"
    };

    classScope.innerHTML = "";

    classes.forEach(function (className) {

        const classItem =
            document.createElement("div");

        classItem.className = "class-item";

        classItem.innerHTML = `
            <span class="check">✓</span>
            <span>${escapeHtml(displayNames[className] || className)}</span>
        `;

        classScope.appendChild(classItem);
    });
}


/* =========================================================
   GENERATE
========================================================= */

async function generateSmartTimetable() {

    const generateButton =
        document.getElementById("generateBtn");

    const resultSummary =
        document.getElementById("resultSummary");

    const result =
        document.getElementById("timetableResult");

    if (!generateButton || !resultSummary || !result) {
        return;
    }

    generateButton.disabled = true;

    showStatus(
        "Generating Smart Timetable...",
        "loading"
    );

    resultSummary.textContent =
        "Generating...";

    result.innerHTML = `
        <div class="loading-box">
            Generating the master timetable for all eligible classes...
        </div>
    `;

    try {

        const response =
            await fetch("/generate_smart_timetable", {
                method: "POST",
                headers: {
                    "Content-Type": "application/json"
                }
            });

        const data =
            await response.json();

        if (!response.ok || !data.success) {
            throw new Error(
                data.message ||
                "Smart timetable generation failed."
            );
        }

        const timetable =
            Array.isArray(data.timetable)
                ? data.timetable
                : [];

        if (!timetable.length) {
            throw new Error(
                "No timetable entries were generated."
            );
        }

        currentShiftValue =
            data.shift || currentShiftValue;

        academicYearValue =
            data.academic_year || academicYearValue;

        semesterTypeValue =
            data.semester_type || semesterTypeValue;

        generatedTimetableValue = timetable;

        renderGeneratedTimetable(timetable);
        setReplaceButtonState(true, false);

        const classCount =
            new Set(
                timetable.map(function (entry) {
                    return entry.class_name;
                })
            ).size;

        resultSummary.textContent =
            `${classCount} classes | ${timetable.length} periods`;

        showStatus(
            data.message ||
            "Smart timetable generated successfully.",
            "success"
        );

    }
    catch (error) {

        console.error(
            "Smart Timetable Error:",
            error
        );

        resultSummary.textContent =
            "Generation failed.";

        result.innerHTML = `
            <div class="error-box">
                ${escapeHtml(error.message)}
            </div>
        `;

        showStatus(
            error.message ||
            "An error occurred while generating the smart timetable.",
            "error"
        );

    }
    finally {

        generateButton.disabled = false;
    }
}


/* =========================================================
   REPLACE MANUAL TIMETABLE
========================================================= */

async function replaceManualTimetable() {

    const replaceButton =
        document.getElementById("replaceBtn");

    if (!replaceButton || !generatedTimetableValue.length) {
        return;
    }

    const confirmed = window.confirm(
        "This will replace the current Manual Department Timetable entries for " +
        `${currentShiftValue} / ${semesterTypeValue} Semester (${academicYearValue})` +
        ". Existing entries for other shifts or semesters will remain unchanged.\n\n" +
        "Do you want to continue?"
    );

    if (!confirmed) {
        return;
    }

    replaceButton.disabled = true;
    replaceButton.textContent = "Replacing...";

    showStatus(
        "Replacing the Manual Department Timetable...",
        "loading"
    );

    try {

        const response =
            await fetch("/replace_smart_timetable", {
                method: "POST",
                headers: {
                    "Content-Type": "application/json"
                },
                body: JSON.stringify({
                    timetable: generatedTimetableValue,
                    shift: currentShiftValue,
                    academic_year: academicYearValue,
                    semester_type: semesterTypeValue
                })
            });

        const data =
            await response.json();

        if (!response.ok || !data.success) {
            throw new Error(
                data.message ||
                "Manual timetable replacement failed."
            );
        }

        replaceButton.textContent =
            "Manual Timetable Replaced";
        replaceButton.disabled = true;
        replaceButton.classList.add("replaced");

        showStatus(
            data.message ||
            "Manual timetable replaced successfully.",
            "success"
        );

    }
    catch (error) {

        console.error(
            "Smart Timetable Replacement Error:",
            error
        );

        replaceButton.disabled = false;
        replaceButton.textContent =
            "Replace Manual Timetable";
        replaceButton.classList.remove("replaced");

        showStatus(
            error.message ||
            "An error occurred during timetable replacement.",
            "error"
        );
    }
}


function setReplaceButtonState(show, replaced) {

    const replaceButton =
        document.getElementById("replaceBtn");

    if (!replaceButton) {
        return;
    }

    replaceButton.hidden = !show;
    replaceButton.disabled = !show || replaced;
    replaceButton.textContent =
        replaced
            ? "Manual Timetable Replaced"
            : "Replace Manual Timetable";

    replaceButton.classList.toggle(
        "replaced",
        Boolean(replaced)
    );
}


/* =========================================================
   MASTER TIMETABLE RENDERING
========================================================= */

function renderGeneratedTimetable(timetable) {

    const container =
        document.getElementById("timetableResult");

    if (!container) {
        return;
    }

    if (!timetable || timetable.length === 0) {

        container.innerHTML = `
            <div class="empty-result">
                <div class="icon">📅</div>
                <h3>No Timetable Generated</h3>
                <p>No timetable entries are available.</p>
            </div>
        `;

        return;
    }

    const dayNames = {
        1: "Day I",
        2: "Day II",
        3: "Day III",
        4: "Day IV",
        5: "Day V",
        6: "Day VI"
    };

    const classOrder = [
        "BCA1",
        "BCA2",
        "BCA3",
        "MCA1",
        "MCA2"
    ];

    const classDisplayNames = {
        BCA1: "I BCA",
        BCA2: "II BCA",
        BCA3: "III BCA",
        MCA1: "I MCA",
        MCA2: "II MCA"
    };

    const periodTimes =
        getPeriodTimes();

    const timetableMap = {};

    timetable.forEach(function (row) {

        const day =
            Number(row.day_order);

        const className =
            String(row.class_name || "");

        const period =
            Number(row.period_no);

        if (!timetableMap[day]) {
            timetableMap[day] = {};
        }

        if (!timetableMap[day][className]) {
            timetableMap[day][className] = {};
        }

        timetableMap[day][className][period] = row;
    });

    const generatedClasses =
        classOrder.filter(function (className) {

            return timetable.some(function (row) {
                return row.class_name === className;
            });

        });

    let html = `
        <div class="master-timetable">

            <div class="college-title">
                THANTHAI PERIYAR GOVERNMENT ARTS AND SCIENCE COLLEGE
                (AUTONOMOUS), TIRUCHIRAPPALLI - 620 023
            </div>

            <div class="department-title">
                DEPARTMENT OF COMPUTER APPLICATIONS
            </div>

            <div class="timetable-title">
                TIME TABLE FOR
                ${escapeHtml(
                    (semesterTypeValue || "").toUpperCase()
                )}
                SEMESTER
                (${escapeHtml(academicYearValue || "")})
            </div>

            <table class="master-timetable-table">

                <thead>
                    <tr>
                        <th rowspan="3">Day Order</th>
                        <th rowspan="3">Class</th>
                        <th colspan="5">Hours</th>
                    </tr>

                    <tr>
                        <th>1</th>
                        <th>2</th>
                        <th>3</th>
                        <th>4</th>
                        <th>5</th>
                    </tr>

                    <tr>
                        <th>${escapeHtml(periodTimes[1])}</th>
                        <th>${escapeHtml(periodTimes[2])}</th>
                        <th>${escapeHtml(periodTimes[3])}</th>
                        <th>${escapeHtml(periodTimes[4])}</th>
                        <th>${escapeHtml(periodTimes[5])}</th>
                    </tr>
                </thead>

                <tbody>
    `;

    for (let day = 1; day <= 6; day++) {

        const classesForDay = generatedClasses;

        classesForDay.forEach(function (className, index) {

            const classRows =
                timetableMap[day] &&
                timetableMap[day][className]
                    ? timetableMap[day][className]
                    : {};

            html += `<tr>`;

            if (index === 0) {

                html += `
                    <td
                        class="day-order-cell"
                        rowspan="${classesForDay.length}"
                    >
                        <strong>
                            ${dayNames[day]}
                        </strong>
                    </td>
                `;
            }

            html += `
                <td class="class-cell">
                    <strong>
                        ${escapeHtml(
                            classDisplayNames[className] ||
                            className
                        )}
                    </strong>
                </td>
            `;

            for (let period = 1; period <= 5; period++) {

                const row =
                    classRows[period];

                if (!row) {

                    html += `
                        <td class="empty-slot">*</td>
                    `;

                    continue;
                }

                const subjectCode =
                    row.subject_code || "";

                const subjectName =
                    row.subject_name || "";

                const faculty =
                    row.faculty_name ||
                    "Faculty Not Assigned";

                const room =
                    row.room_name ||
                    row.room_number ||
                    "";

                const labClass =
                    String(room).trim().toUpperCase() === "LAB";

                html += `
                    <td class="timetable-slot">

                        <strong>
                            ${escapeHtml(subjectCode)}
                        </strong>

                        <br>

                        ${escapeHtml(subjectName)}

                        <br>

                        <span class="faculty-name">
                            ${escapeHtml(faculty)}
                        </span>

                        <br>

                        <span class="room-name ${
                            labClass ? "lab-room" : ""
                        }">
                            ${escapeHtml(room)}
                        </span>

                    </td>
                `;
            }

            html += `</tr>`;
        });
    }

    html += `
                </tbody>
            </table>
        </div>
    `;

    container.innerHTML = html;
}


/* =========================================================
   PERIOD TIMES
========================================================= */

function getPeriodTimes() {

    if (currentShiftValue === "Shift II") {

        return {
            1: "01:10 - 02:00",
            2: "02:00 - 02:50",
            3: "02:50 - 03:40",
            4: "03:40 - 04:30",
            5: "04:30 - 05:20"
        };
    }

    return {
        1: "09:30 - 10:25",
        2: "10:25 - 11:20",
        3: "11:20 - 12:15",
        4: "12:15 - 01:10",
        5: "01:10 - 02:05"
    };
}


/* =========================================================
   STATUS
========================================================= */

function showStatus(message, type) {

    const statusMessage =
        document.getElementById("statusMessage");

    if (!statusMessage) {
        return;
    }

    statusMessage.textContent =
        message || "";

    statusMessage.className =
        type
            ? `status-message status-${type}`
            : "status-message";
}


/* =========================================================
   CLEAR
========================================================= */

function clearTimetable() {

    generatedTimetableValue = [];
    setReplaceButtonState(false, false);

    const resultSummary =
        document.getElementById("resultSummary");

    const result =
        document.getElementById("timetableResult");

    if (resultSummary) {
        resultSummary.textContent =
            "No timetable generated.";
    }

    if (result) {
        result.innerHTML = `
            <div class="empty-result">
                <div class="icon">📅</div>
                <h3>No Timetable Generated</h3>
                <p>Click "Generate Smart Timetable" to create the master timetable.</p>
            </div>
        `;
    }

    showStatus("", "");
}


/* =========================================================
   HTML ESCAPE
========================================================= */

function escapeHtml(value) {

    return String(value)
        .replace(/&/g, "&amp;")
        .replace(/</g, "&lt;")
        .replace(/>/g, "&gt;")
        .replace(/"/g, "&quot;")
        .replace(/'/g, "&#039;");
}
