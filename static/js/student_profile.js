//=========================================
// Page Load
//=========================================

window.onload = function () {

    loadStudentProfile();

};


//=========================================
// Load Student Profile
//=========================================

function loadStudentProfile() {

    fetch("/get_student_dashboard")

        .then(response => response.json())

        .then(data => {

            if (!data.success) {

                window.location.href =
                    "/student_login";

                return;

            }


            document.getElementById("registerNumber").textContent =
                data.register_number;

            document.getElementById("studentName").textContent =
                data.student_name;

            document.getElementById("department").textContent =
                data.department;

            document.getElementById("semester").textContent =
                "Semester " + data.semester;


            // Academic settings
            fetch("/get_active_settings")

                .then(response => response.json())

                .then(settings => {

                    document.getElementById("academicYear").textContent =
                        settings.academic_year;

                    document.getElementById("semesterType").textContent =
                        settings.semester_type;

                });

        })

        .catch(error => {

            console.log(
                "Student Profile Error:",
                error
            );

        });

}