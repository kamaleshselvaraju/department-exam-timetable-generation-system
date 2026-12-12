function escapeHtml(value) {
    return String(value ?? "").replace(/[&<>"']/g, ch => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;", "'":"&#39;"}[ch]));
}

let selectedId = "";


//====================================
// Page Load
//====================================

window.onload = function () {

    loadStudents();

    document.getElementById("department")
        .addEventListener("change", function () {

            loadSemesters();

            updateStudentShiftOptions();

        });


    document.getElementById("semester")
        .addEventListener("change", function () {

            updateStudentShiftOptions();

        });


    document.getElementById("save")
        .addEventListener("click", saveStudent);

    document.getElementById("update")
        .addEventListener("click", updateStudent);

    document.getElementById("delete")
        .addEventListener("click", deleteStudent);

    document.getElementById("clear")
        .addEventListener("click", clearForm);

    document.getElementById("search")
        .addEventListener("keyup", searchStudent);

};

//====================================
// Update Student Shift Options
//====================================

function loadSemesters(selectedSemester = "") {
    const department = document.getElementById("department").value;
    const semester = document.getElementById("semester");

    semester.innerHTML = '<option value="">Select Semester</option>';

    const maxSemester = department === "BCA" ? 6 : department === "MCA" ? 4 : 0;
    for (let number = 1; number <= maxSemester; number++) {
        const option = document.createElement("option");
        option.value = String(number);
        option.textContent = `Semester ${number}`;
        semester.appendChild(option);
    }

    if (selectedSemester !== "") {
        semester.value = String(selectedSemester);
    }
}

function updateStudentShiftOptions() {
    const shift = document.getElementById("shift");
    const activeShift = shift.dataset.adminShift || shift.value || "Shift I";
    shift.innerHTML = `<option value="${escapeHtml(activeShift)}">${escapeHtml(activeShift)}</option>`;
    shift.value = activeShift;
}

//====================================
// Load Students
//====================================

function loadStudents() {
    fetch("/get_student")
        .then(response => response.json())
        .then(data => {
            const table = data.map(student => `
                <tr data-record="${encodeURIComponent(JSON.stringify(student))}" style="cursor:pointer">
                    <td>${escapeHtml(student.register_number)}</td>
                    <td>${escapeHtml(student.student_name)}</td>
                    <td>${escapeHtml(student.department)}</td>
                    <td>${escapeHtml(student.semester)}</td>
                    <td>${escapeHtml(student.shift || "")}</td>
                </tr>`).join("");
            const target = document.getElementById("studentTable");
            target.innerHTML = table;
            target.querySelectorAll("tr[data-record]").forEach(row => row.addEventListener("click", () => {
                const student = JSON.parse(decodeURIComponent(row.dataset.record));
                selectStudent(student.student_id, student.register_number, student.student_name,
                    student.department, student.semester, student.shift);
            }));
        })
        .catch(error => console.error("Student Loading Error:", error));
}

//====================================
// Save Student
//====================================

function saveStudent() {

    let registerNumber =
        document.getElementById("register_number").value.trim();

    let studentName =
        document.getElementById("student_name").value.trim();

    let department =
        document.getElementById("department").value;

    let semester =
        document.getElementById("semester").value;

    let shift =
        document.getElementById("shift").value;


    if (
        registerNumber === "" ||
        studentName === "" ||
        department === "" ||
        semester === "" ||
        shift === ""
    ) {

        alert("Please fill all required fields.");

        return;

    }


    fetch("/add_student", {

        method: "POST",

        headers: {

            "Content-Type": "application/json"

        },

        body: JSON.stringify({

            register_number: registerNumber,

            student_name: studentName,

            department: department,

            semester: semester,

            shift: shift

        })

    })

        .then(response => response.json())

        .then(data => {

            alert(data.message || "Account creation request completed.");

            loadStudents();

            clearForm();

        })

        .catch(error => {

            console.log("Save Student Error:", error);

        });

}


//====================================
// Select Student
//====================================

function selectStudent(
    id,
    registerNumber,
    studentName,
    department,
    semester,
    shift
) {

    selectedId = id;


    document.getElementById("register_number").value =
        registerNumber;


    document.getElementById("student_name").value =
        studentName;


    document.getElementById("department").value =
        department;


    // Load the valid semester options for this department and select the record's semester.
    loadSemesters(semester);


    // Rebuild shift options

    updateStudentShiftOptions();


    // Select student's actual shift

    document.getElementById("shift").value =
        shift || "Shift I";

}

//====================================
// Update Student
//====================================

function updateStudent() {

    if (selectedId === "") {

        alert("Select a student first.");

        return;

    }


    let registerNumber =
        document.getElementById("register_number")
            .value
            .trim();


    let studentName =
        document.getElementById("student_name")
            .value
            .trim();


    let department =
        document.getElementById("department").value;


    let semester =
        document.getElementById("semester").value;


    let shift =
        document.getElementById("shift").value;


    if (
        registerNumber === "" ||
        studentName === "" ||
        department === "" ||
        semester === "" ||
        shift === ""
    ) {

        alert("Please fill all required fields.");

        return;

    }


    fetch(
        "/update_student/" + selectedId,
        {

            method: "PUT",

            headers: {

                "Content-Type":
                    "application/json"

            },

            body: JSON.stringify({

                register_number:
                    registerNumber,

                student_name:
                    studentName,

                department:
                    department,

                semester:
                    semester,

                shift:
                    shift

            })

        }

    )

        .then(response => response.json())

        .then(data => {

            alert(data.message);

            loadStudents();

            clearForm();

        })

        .catch(error => {

            console.log(
                "Update Student Error:",
                error
            );

        });

}


//====================================
// Delete Student
//====================================

function deleteStudent() {

    if (selectedId === "") {

        alert("Select a student first.");

        return;

    }


    if (!confirm("Are you sure you want to delete this student?")) {

        return;

    }


    fetch("/delete_student/" + selectedId, {

        method: "DELETE"

    })

        .then(response => response.json())

        .then(data => {

            alert(data.message);

            loadStudents();

            clearForm();

        })

        .catch(error => {

            console.log("Delete Student Error:", error);

        });

}


//====================================
// Clear Form
//====================================

function clearForm() {

    selectedId = "";


    document.getElementById("register_number")
        .value = "";


    document.getElementById("student_name")
        .value = "";


    document.getElementById("department")
        .selectedIndex = 0;


    document.getElementById("semester")
        .innerHTML =
            "<option value=''>Select Semester</option>";


    updateStudentShiftOptions();

}


//====================================
// Search Student
//====================================

function searchStudent() {

    let value =
        document.getElementById("search").value
            .toLowerCase()
            .trim();


    let rows =
        document.querySelectorAll("#studentTable tr");


    rows.forEach(function (row) {

        let text =
            row.innerText.toLowerCase();


        row.style.display =
            text.includes(value)
                ? ""
                : "none";

    });

}