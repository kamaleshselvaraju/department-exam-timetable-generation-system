window.onload = function () {
    loadFacultyTimetable();
};

function escapeHtml(value) {
    return String(value ?? "").replace(/[&<>"']/g, ch => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[ch]));
}

const romanDays = {
    1: "I",
    2: "II",
    3: "III",
    4: "IV",
    5: "V",
    6: "VI"
};

const periodTimes = {

    "Shift I": [
        "09:30 - 10:25",
        "10:25 - 11:20",
        "11:20 - 12:15",
        "12:15 - 01:10",
        "01:10 - 02:05"
    ],

    "Shift II": [
        "01:10 - 02:00",
        "02:00 - 02:50",
        "02:50 - 03:40",
        "03:40 - 04:30",
        "04:30 - 05:20"
    ]

};

function loadFacultyTimetable() {

    fetch("/get_faculty_timetable")

        .then(response => response.json())

        .then(data => {

            console.log(data);

            const shifts = [...new Set(
                data.map(item => item.shift).filter(Boolean)
            )];

            const timeRow =
                document.getElementById("periodTimeRow");

            if (shifts.length === 1) {

                const times = periodTimes[shifts[0]];

                timeRow.innerHTML = times.map(function (time) {

                    return `<th>${time}</th>`;

                }).join("");

            }

            else if (shifts.length > 1) {

                const shiftI = periodTimes["Shift I"];
                const shiftII = periodTimes["Shift II"];

                timeRow.innerHTML = shiftI.map(function (time, index) {

                    return `
                        <th>
                            Shift I : ${time}
                            <br>
                            Shift II : ${shiftII[index]}
                        </th>
                    `;

                }).join("");

            }

            else {

                timeRow.innerHTML = "";

            }

            document.getElementById("facultyName").textContent =
                data.length > 0 ? (data[0].faculty_name || "") : "My Timetable";

            document.getElementById("academicYear").textContent =
                data.length > 0 ? (data[0].academic_year || "") : "";

            document.getElementById("semesterType").textContent =
                data.length > 0 ? (data[0].semester_type || "") : "";

            let html = "";

            for (let day = 1; day <= 6; day++) {

                html += "<tr>";

                html += "<td><b>Day " + romanDays[day] + "</b></td>";

                for (let period = 1; period <= 5; period++) {

                //     let record = data.find(item =>

                //         Number(item.day_order) == day &&
                //         Number(item.period_no) == period

                //     );

                //     if (record) {

                //         html += `
                // <td>

                //     <strong>${escapeHtml(record.subject_name)}</strong>

                //     <br><br>

                //     CLASS : ${escapeHtml(record.class_name)}

                // </td>
                //  `;

                //     }

                //     else {

                //         html += "<td></td>";

                //     }
                let records = data.filter(item =>

                    Number(item.day_order) == day &&
                    Number(item.period_no) == period

                );

                if (records.length > 0) {

                    html += "<td>";

                    records.forEach(function (record) {

                        html += `
                            <div class="faculty-shift-entry">

                                <strong>${escapeHtml(record.subject_name)}</strong>

                                <br>

                                CLASS : ${escapeHtml(record.class_name)}

                                <br>

                                SHIFT : ${escapeHtml(record.shift)}

                            </div>

                            <hr>
                        `;

                    });

                    html += "</td>";

                }

                else {

                    html += "<td></td>";

                }

                }

                html += "</tr>";

            }

            document.getElementById("tableBody").innerHTML = html;

        });

}