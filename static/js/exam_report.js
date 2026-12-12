function escapeHtml(value) {
    return String(value ?? "").replace(/[&<>"']/g, ch => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;", "'":"&#39;"}[ch]));
}

//=========================================
// Page Load
//=========================================

window.onload = function () {

    loadExamReport();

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
// Get Month and Year
//=========================================

function getMonthYear(dateValue) {

    if (!dateValue) {
        return "";
    }

    let date = new Date(dateValue);

    let month =
        date.toLocaleString("en-US", {
            month: "long"
        });

    let year =
        date.getFullYear();

    return month.toUpperCase() + " " + year;
}


//=========================================
// Format Time
//=========================================

function formatTime(timeValue) {

    if (!timeValue) {
        return "";
    }

    let parts =
        String(timeValue).split(":");

    let hours =
        Number(parts[0]);

    let minutes =
        parts[1];

    let period =
        hours >= 12 ? "P.M" : "A.M";

    hours =
        hours % 12;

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
// Load Exam Report
//=========================================

function loadExamReport() {

    let examName =
        document.getElementById("exam_name").value;

    // fetch(
    //     "/get_exam_report?exam_name=" +
    //     encodeURIComponent(examName)
    // )
    let academicYear =
    document.getElementById("academic_year").value;

    let semesterType =
        document.getElementById("active_semester").value;


    fetch(
        "/get_exam_report?exam_name=" +
        encodeURIComponent(examName) +

        "&academic_year=" +
        encodeURIComponent(academicYear) +

        "&semester_type=" +
        encodeURIComponent(semesterType)
    )

        .then(response => response.json())

        .then(data => {

            console.log(data);


            if (!data || data.length === 0) {

                document.getElementById("reportTitle").textContent =
                    examName.toUpperCase();

                document.getElementById("reportTime").textContent =
                    "";

                document.getElementById("examReportBody").innerHTML = `
                <tr>
                    <td colspan="6">
                        No examination timetable available.
                    </td>
                </tr>
            `;

                return;

            }


            //=========================================
            // Exam Title
            //=========================================

            let firstDate =
                data[0].exam_date;

            let monthYear =
                getMonthYear(firstDate);


            document.getElementById("reportTitle").textContent =
                examName.toUpperCase() +
                " SCHEDULE – " +
                monthYear;


            //=========================================
            // Exam Time
            //=========================================

            let startTime =
                formatTime(data[0].start_time);

            let endTime =
                formatTime(data[0].end_time);


            document.getElementById("reportTime").textContent =
                "TIME : " +
                startTime +
                " TO " +
                endTime;


            //=========================================
            // Class Mapping
            //=========================================

            const classes = [

                // {
                //     department: "MCA2",
                //     title: "II - MCA"
                // },

                {
                    department: "BCA1",
                    title: "I - BCA"
                },

                {
                    department: "BCA2",
                    title: "II - BCA"
                },

                {
                    department: "BCA3",
                    title: "III - BCA"
                },

                {
                    department: "MCA1",
                    title: "I - MCA"
                },

                {
                    department: "MCA2",
                    title: "II - MCA"
                }

            ];


            //=========================================
            // Get Unique Exam Dates
            //=========================================

            let dates = [];

            data.forEach(function (item) {

                let date =
                    item.exam_date;

                if (!dates.includes(date)) {

                    dates.push(date);

                }

            });


            //=========================================
            // Build Report Table
            //=========================================

            let html = "";


            dates.forEach(function (date) {

                html += "<tr>";


                //=====================================
                // Date
                //=====================================

                html += `
                <td>
                    <strong>
                        ${escapeHtml(formatDate(date))}
                    </strong>
                </td>
            `;


                //=====================================
                // Classes
                //=====================================

                classes.forEach(function (cls) {

                    let records =
                        data.filter(function (item) {

                            return (
                                item.exam_date === date &&
                                item.department === cls.department
                            );

                        });


                    if (records.length > 0) {

                        let content = "";


                        records.forEach(function (record) {

                            content += `

                            <div class="report-cell">

                                <strong>
                                    ${escapeHtml(record.subject_code)}
                                </strong>

                                <br>

                                ${escapeHtml(record.subject_name)}

                            </div>

                        `;

                        });


                        html += `
                        <td>
                            ${content}
                        </td>
                    `;

                    }

                    else {

                        html += "<td></td>";

                    }

                });


                html += "</tr>";

            });


            document.getElementById("examReportBody").innerHTML =
                html;

        })

        .catch(error => {

            console.error(
                "Exam Report Error:",
                error
            );

        });

}


//=========================================
// Change Report
//=========================================

function changeReport() {

    let reportType =
        document.getElementById("reportType").value;


    if (reportType === "department") {

        window.location =
            "/report";

    }

    else {

        window.location =
            "/exam_report";

    }

}