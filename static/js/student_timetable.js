//=========================================
// Page Load
//=========================================

window.onload = function () {
    loadStudentTimetable();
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

//=========================================
// Load Student Timetable
//=========================================

function loadStudentTimetable() {

    fetch("/get_student_timetable")

        .then(response => response.json())

        .then(data => {

            console.log(data);

            const times =
                periodTimes[data.shift] || periodTimes["Shift I"];

            document.getElementById("periodTimeRow").innerHTML =
                times.map(function (time) {

                    return `<th>${time}</th>`;

                }).join("");


            if (!data.success) {

                window.location.href =
                    "/student_login";

                return;

            }


            //=========================================
            // Student Information
            //=========================================

            document.getElementById("studentName").textContent = data.student_name || "";

            document.getElementById("registerNumber").textContent = data.register_number || "";

            document.getElementById("studentDepartment").textContent = data.department || "";

            document.getElementById("studentSemester").textContent =
                "Semester " + data.semester;

            document.getElementById("academicYear").textContent = data.academic_year || "";

            document.getElementById("semesterType").textContent = data.semester_type || "";


            //=========================================
            // Create Timetable
            //=========================================

            let timetable = data.timetable;

            let html = "";


            for (let day = 1; day <= 6; day++) {

                html += "<tr>";

                html += `
                    <td>
                        <strong>
                            Day ${romanDays[Number(day)]}
                        </strong>
                    </td>
                `;


                for (let period = 1; period <= 5; period++) {

                    let record = timetable.find(function (item) {

                        return (

                            Number(item.day_order) === day &&

                            Number(item.period_no) === period

                        );

                    });


                    if (record) {

                        let faculty = "";

                        let room = "";


                        if (record.faculty_name) {

                            faculty = `
                                <br>
                                <span class="faculty-name">
                                    ${escapeHtml(record.faculty_name)}
                                </span>
                            `;

                        }


                        if (record.room_number) {

                            room = `
                                <br>
                                <span class="room-number">
                                    Room : ${escapeHtml(record.room_number)}
                                </span>
                            `;

                        }


                        html += `

                            <td>

                                <div class="subject-cell">

                                    <span class="subject-code">
                                        ${escapeHtml(record.subject_code)}
                                    </span>

                                    <br>

                                    <span class="subject-name">
                                        ${escapeHtml(record.subject_name)}
                                    </span>

                                    ${faculty}

                                    ${room}

                                </div>

                            </td>

                        `;

                    }

                    else {

                        html += "<td></td>";

                    }

                }


                html += "</tr>";

            }


            document.getElementById("tableBody").innerHTML =
                html;

        })

        .catch(error => {

            console.log(
                "Student Timetable Error:",
                error
            );

        });

}