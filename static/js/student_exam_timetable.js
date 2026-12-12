function escapeHtml(value) {
    return String(value ?? "").replace(/[&<>"']/g, ch => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;", "'":"&#39;"}[ch]));
}

//=========================================
// Page Load
//=========================================

window.onload = function () {

    loadStudentExamTimetable();

};


//=========================================
// Format Date as DD/MM/YYYY
//=========================================

function formatDate(dateValue) {

    if (!dateValue) {
        return "";
    }

    let date = new Date(dateValue);

    let day =
        String(date.getDate()).padStart(2, "0");

    let month =
        String(date.getMonth() + 1).padStart(2, "0");

    let year =
        date.getFullYear();

    return day + "/" + month + "/" + year;
}


//=========================================
// Format Time
//=========================================

function formatTime(timeValue) {

    if (!timeValue) {
        return "";
    }

    let parts = String(timeValue).split(":");

    let hours = Number(parts[0]);
    let minutes = parts[1];

    let period = hours >= 12 ? "PM" : "AM";

    hours = hours % 12;

    if (hours === 0) {
        hours = 12;
    }

    return (
        String(hours).padStart(2, "0") +
        ":" +
        minutes +
        " " +
        period
    );
}


//=========================================
// Load Student Exam Timetable
//=========================================

function loadStudentExamTimetable() {

    fetch("/get_student_exam_timetable")

        .then(response => response.json())

        .then(data => {

            console.log(data);


            //=========================================
            // Login Check
            //=========================================

            if (!data.success) {

                window.location.href =
                    "/student_login";

                return;

            }


            //=========================================
            // Student Information
            //=========================================

            document.getElementById("studentName").textContent =
                data.student_name;

            document.getElementById("registerNumber").textContent =
                data.register_number;

            document.getElementById("studentDepartment").textContent =
                data.department;

            document.getElementById("studentSemester").textContent =
                "Semester " + data.semester;

            document.getElementById("academicYear").textContent =
                data.academic_year;

            document.getElementById("semesterType").textContent =
                data.semester_type;


            //=========================================
            // Exam Data
            //=========================================

            let exams =
                data.exam_timetable;

            let html = "";


            if (!exams || exams.length === 0) {

                html = `
                    <tr>

                        <td colspan="5">

                            No examination timetable
                            available.

                        </td>

                    </tr>
                `;

            }


            else {

                exams.forEach(function (exam) {

                    let formattedDate =
                        formatDate(exam.exam_date);

                    let startTime =
                        formatTime(exam.start_time);

                    let endTime =
                        formatTime(exam.end_time);


                    html += `

                        <tr>

                            <td>
                                <strong>
                                    ${escapeHtml(formattedDate)}
                                </strong>
                            </td>

                            <td>
                                <strong class="subject-code">
                                    ${escapeHtml(exam.subject_code)}
                                </strong>
                            </td>

                            <td class="subject-name">
                                ${escapeHtml(exam.subject_name)}
                            </td>

                            <td>
                                ${escapeHtml(startTime)}
                            </td>

                            <td>
                                ${escapeHtml(endTime)}
                            </td>

                        </tr>

                    `;

                });

            }


            document.getElementById("examTableBody").innerHTML =
                html;

        })

        .catch(error => {
            console.log(
                "Student Exam Timetable Error:",
                error
            );

        });

}