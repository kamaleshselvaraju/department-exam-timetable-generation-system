function escapeHtml(value) {
    return String(value ?? "").replace(/[&<>"']/g, ch => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;", "'":"&#39;"}[ch]));
}

window.onload = function () {

    loadCurrentShift();
    loadSettings();

};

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

function loadCurrentShift() {

    fetch("/get_admin_shift")

        .then(response => response.json())

        .then(data => {

            if (data.success) {

                document.getElementById("currentShift").innerText =
                    data.shift;

                const times =
                    periodTimes[data.shift] || periodTimes["Shift I"];

                document.getElementById("periodTimeRow").innerHTML =
                    times.map(function (time) {

                        return `<th>${time}</th>`;

                    }).join("");

            }

            else {

                window.location.href = "/select_shift";

            }

        })

        .catch(error => {

            console.log("Shift Error:", error);

        });

}

function loadSettings() {

    fetch("/get_active_settings")

        .then(response => response.json())

        .then(settings => {

            // Set default values from Academic Settings
            document.getElementById("academic_year").value =
                settings.academic_year;

            document.getElementById("active_semester").value =
                settings.semester_type;

            loadReport();

        })

        .catch(error => {

            console.log(error);

        });

}


function loadReport() {

    let year =
        document.getElementById("academic_year").value;

    let semester =
        document.getElementById("active_semester").value;

    let selectedClass =
        document.getElementById("classFilter").value;

    // Save Academic Settings
    fetch("/save_active_settings", {

        method: "POST",

        headers: {
            "Content-Type": "application/json"
        },

        body: JSON.stringify({

            academic_year: year,
            semester_type: semester

        })

    })
        .then(response => response.json())
        .then(data => {
            console.log(data.message);
        })
        .catch(error => {
            console.log(error);
        });

    document.getElementById("reportTitle").textContent =
        "TIME TABLE FOR " +
        semester.toUpperCase() +
        " SEMESTER (" +
        year +
        ")";

    fetch(
        "/get_report?semester_type=" +
        encodeURIComponent(semester)
    )

        .then(response => response.json())

        .then(data => {

            console.log(data);

            const classes = [

                {
                    department: "BCA",
                    className: "I BCA",
                    semesters: ["1", "2"]
                },

                {
                    department: "BCA",
                    className: "II BCA",
                    semesters: ["3", "4"]
                },

                {
                    department: "BCA",
                    className: "III BCA",
                    semesters: ["5", "6"]
                },

                {
                    department: "MCA",
                    className: "I MCA",
                    semesters: ["1", "2"]
                },

                {
                    department: "MCA",
                    className: "II MCA",
                    semesters: ["3", "4"]
                }

            ];


            function normalizeDepartment(value) {

                value = String(value)
                    .trim()
                    .toUpperCase();

                if (value.startsWith("BCA")) {
                    return "BCA";
                }

                if (value.startsWith("MCA")) {
                    return "MCA";
                }

                return value;

            }


            let html = "";


            for (let day = 1; day <= 6; day++) {

                let filteredClasses = classes;

                if (selectedClass != "ALL") {

                    filteredClasses = classes.filter(function (c) {

                        if (selectedClass == "BCA1")
                            return c.className == "I BCA";

                        if (selectedClass == "BCA2")
                            return c.className == "II BCA";

                        if (selectedClass == "BCA3")
                            return c.className == "III BCA";

                        if (selectedClass == "MCA1")
                            return c.className == "I MCA";

                        if (selectedClass == "MCA2")
                            return c.className == "II MCA";

                    });

                }

                for (let i = 0; i < filteredClasses.length; i++) {

                    let currentClass = filteredClasses[i];

                    html += "<tr>";

                    if (i == 0) {

                        html += `
                        <td rowspan="${filteredClasses.length}">
                            <strong>Day ${romanDays[day]}</strong>
                        </td>
                    `;

                    }


                    html += `
                    <td>
                        <strong>${escapeHtml(currentClass.className)}</strong>
                    </td>
                `;

                    for (let period = 1; period <= 5; period++) {

                        let record = data.find(function (item) {

                            let department =
                                normalizeDepartment(item.department);

                            let sem =
                                String(item.semester).trim();

                            return (

                                department === currentClass.department &&

                                currentClass.semesters.includes(sem) &&

                                Number(item.day_order) === day &&

                                Number(item.period_no) === period

                            );

                        });


                        if (record) {

                            html += `
                                <td>

                                    <div class="report-cell">

                                        <strong>
                                            ${escapeHtml(record.subject_code)}
                                        </strong>

                                        <br>

                                        ${escapeHtml(record.subject_name)}

                                        ${record.faculty_name
                                            ? `<br>${escapeHtml(record.faculty_name)}`
                                            : ""
                                        }

                                        ${record.room_number
                                            ? `<br>Room : ${escapeHtml(record.room_number)}`
                                            : ""
                                        }

                                    </div>

                                </td>
                             `;

                        }
                        else {

                            html += `
                                <td class="free-period">
                                    *
                                </td>
                            `;

                        }

                    }

                    html += "</tr>";

                }

            }

            document.getElementById("reportBody").innerHTML = html;

        })

        .catch(error => {

            console.log(error);

        });

}


function changeReport() {

    let reportType =
        document.getElementById("reportType").value;

    if (reportType == "department") {

        window.location = "/report";

    }

    else if (reportType == "exam") {

        window.location = "/exam_report";

    }

}

function saveAndGenerateReport() {

    let year =
        document.getElementById("academic_year").value;

    let semester =
        document.getElementById("active_semester").value;

    fetch("/save_active_settings", {

        method: "POST",

        headers: {
            "Content-Type": "application/json"
        },

        body: JSON.stringify({

            academic_year: year,

            semester_type: semester

        })

    })

        .then(response => response.json())

        .then(data => {

            console.log(data.message);

            loadReport();

        });

}