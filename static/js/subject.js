function escapeHtml(value) {
    return String(value ?? "").replace(/[&<>"']/g, ch => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;", "'":"&#39;"}[ch]));
}

let selectedId = "";
let pendingFacultyId = "";

window.onload = function () {

    loadSemester();

    loadFaculty();

    loadSubject();

    document.getElementById("search")
        .addEventListener("keyup", searchSubject);

};

function loadSubject() {
    fetch("/get_subject")
        .then(response => {
            if (!response.ok) throw new Error("Server Error");
            return response.json();
        })
        .then(data => {
            const table = data.map(s => `
                <tr data-record="${encodeURIComponent(JSON.stringify(s))}" style="cursor:pointer">
                    <td>${escapeHtml(s.subject_code)}</td>
                    <td>${escapeHtml(s.subject_name)}</td>
                    <td>${escapeHtml(s.department)}</td>
                    <td>${escapeHtml(s.semester)}</td>
                    <td>${escapeHtml(s.faculty_name)}</td>
                    <td>${escapeHtml(s.weekly_periods ?? 4)}</td>
                </tr>`).join("");
            const target = document.getElementById("subjectTable");
            target.innerHTML = table;
            target.querySelectorAll("tr[data-record]").forEach(row => row.addEventListener("click", () => {
                const item = JSON.parse(decodeURIComponent(row.dataset.record));
                selectSubject(item.subject_id, item.subject_code, item.subject_name, item.department,
                    item.semester, item.faculty_id, Number(item.weekly_periods) || 4);
            }));
        })
        .catch(error => console.error(error));
}

function saveSubject() {

    fetch("/add_subject", {

        method: "POST",

        headers: {
            "Content-Type": "application/json"
        },

        body: JSON.stringify({

            subject_code: document.getElementById("subject_code").value,

            subject_name: document.getElementById("subject_name").value,

            department: document.getElementById("department").value,

            semester: document.getElementById("semester").value,

            faculty_id: document.getElementById("faculty_id").value,

            weekly_periods: document.getElementById("weekly_periods").value

        })

    })

        .then(res => res.json())

        .then(data => {

            alert(data.message);

            loadSubject();

            clearForm();

        });

}

function selectSubject(id, code, name, dept, sem, facultyId, weeklyPeriods) {

    selectedId = id;

    document.getElementById("subject_code").value = code;

    document.getElementById("subject_name").value = name;

    document.getElementById("department").value = dept;

    document.getElementById("semester").value = sem;

    pendingFacultyId = facultyId == null ? "" : String(facultyId);
    const facultySelect = document.getElementById("faculty_id");
    facultySelect.value = pendingFacultyId;

    document.getElementById("weekly_periods").value = weeklyPeriods || 4;

}

function updateSubject() {

    fetch("/update_subject/" + selectedId, {

        method: "PUT",

        headers: {
            "Content-Type": "application/json"
        },

        body: JSON.stringify({

            subject_code: document.getElementById("subject_code").value,

            subject_name: document.getElementById("subject_name").value,

            department: document.getElementById("department").value,

            semester: document.getElementById("semester").value,

            faculty_id: document.getElementById("faculty_id").value,

            weekly_periods: document.getElementById("weekly_periods").value

        })

    })

        .then(res => res.json())

        .then(data => {

            alert(data.message);

            loadSubject();

            clearForm();

        });

}

function deleteSubject() {

    fetch("/delete_subject/" + selectedId, {

        method: "DELETE"

    })

        .then(res => res.json())

        .then(data => {

            alert(data.message);

            loadSubject();

            clearForm();

        });

}

function clearForm() {

    selectedId = "";

    document.getElementById("subject_code").value = "";

    document.getElementById("subject_name").value = "";

    pendingFacultyId = "";
    document.getElementById("faculty_id").value = "";

    document.getElementById("weekly_periods").value = "4";

    document.getElementById("department").selectedIndex = 0;

    document.getElementById("semester").selectedIndex = 0;

}

function loadSemester() {

    let dept = document.getElementById("department").value;

    let semester = document.getElementById("semester");

    semester.innerHTML = "";

    if (dept == "BCA1") {

        semester.innerHTML += `
            <option value="1">Semester 1</option>
            <option value="2">Semester 2</option>
        `;

    }

    else if (dept == "BCA2") {

        semester.innerHTML += `
            <option value="3">Semester 3</option>
            <option value="4">Semester 4</option>
        `;

    }

    else if (dept == "BCA3") {

        semester.innerHTML += `
            <option value="5">Semester 5</option>
            <option value="6">Semester 6</option>
        `;

    }

    else if (dept == "MCA1") {

        semester.innerHTML += `
            <option value="1">Semester 1</option>
            <option value="2">Semester 2</option>
        `;

    }

    else if (dept == "MCA2") {

        semester.innerHTML += `
            <option value="3">Semester 3</option>
            <option value="4">Semester 4</option>
        `;

    }

}

function loadFaculty() {

    fetch("/get_teaching_faculty")

        .then(response => response.json())

        .then(data => {

            let faculty = document.getElementById("faculty_id");

            faculty.innerHTML = `
            <option value="">Select Faculty</option>
        `;

            data.forEach(function (f) {

                faculty.innerHTML += `
                <option value="${escapeHtml(f.faculty_id)}">
                    ${escapeHtml(f.faculty_name)}
                </option>
            `;

            });
            faculty.value = pendingFacultyId;

        })

        .catch(error => {

            console.error("Faculty loading error:", error);

        });

}

//=========================================
// Search Subject
//=========================================

function searchSubject() {

    let value =
        document.getElementById("search")
            .value
            .toLowerCase()
            .trim();

    let rows =
        document.querySelectorAll("#subjectTable tr");

    rows.forEach(function (row) {

        let text =
            row.innerText.toLowerCase();

        row.style.display =
            text.includes(value)
                ? ""
                : "none";

    });

}