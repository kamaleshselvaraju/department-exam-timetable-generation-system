//=========================================
// Student Dashboard
//=========================================

window.onload = function () {

    loadStudentDashboard();
    loadStudentShift();

};


//=========================================
// Load Student Details
//=========================================

function loadStudentDashboard() {

    fetch("/get_student_dashboard")

        .then(response => response.json())

        .then(data => {

            if (!data.success) {

                window.location.href =
                    "/student_login";

                return;

            }


            document.getElementById("studentName").textContent =
                data.student_name;

            document.getElementById("registerNumber").textContent =
                data.register_number;

            document.getElementById("department").textContent =
                data.department;

            document.getElementById("semester").textContent =
                "Semester " + data.semester;

        })

        .catch(error => {

            console.log(
                "Student Dashboard Error:",
                error
            );

        });

}

function loadStudentShift() {

    fetch("/get_student_shift")

        .then(response => response.json())

        .then(data => {

            if (!data.success) {

                window.location.href = "/student_login";

                return;

            }


            document.getElementById("studentShift").innerText =
                data.shift;

        })

        .catch(error => {

            console.log(
                "Student Shift Error:",
                error
            );

        });

}