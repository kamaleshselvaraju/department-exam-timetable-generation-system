function escapeHtml(value) {
    return String(value ?? "").replace(/[&<>"']/g, ch => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;", "'":"&#39;"}[ch]));
}

window.onload = function () {

    loadExamDuty();

}

function formatDate(date) {

    let d = new Date(date);

    let day = String(d.getDate()).padStart(2, "0");
    let month = String(d.getMonth() + 1).padStart(2, "0");
    let year = d.getFullYear();

    return day + "/" + month + "/" + year;

}

function formatTime(time) {

    return String(time).substring(0, 5);

}

function loadExamDuty() {

    fetch("/get_faculty_exam_duty")

        .then(response => response.json())

        .then(data => {

            let html = "";

            data.forEach(function (item) {

                html += `

            <tr>

                <td>${escapeHtml(formatDate(item.exam_date))}</td>

                <td>${escapeHtml(item.shift || "")}</td>

                <td>${escapeHtml(item.session)}</td>

                <td>${escapeHtml(item.subject_code)}</td>

                <td>${escapeHtml(item.subject_name)}</td>

                <td>${escapeHtml(item.department)}</td>

                <td>Semester ${escapeHtml(item.semester)}</td>

                <td>${escapeHtml(formatTime(item.start_time))} - ${escapeHtml(formatTime(item.end_time))}</td>

                <td>${escapeHtml(item.room_number)}</td>

            </tr>

            `;

            });

            if (data.length == 0) {

                html = `

            <tr>

                <td colspan="9">

                    No Exam Duty Assigned

                </td>

            </tr>

            `;

            }

            document.getElementById("examTableBody").innerHTML = html;

        })

        .catch(error => {

            console.log(error);

        });

}
